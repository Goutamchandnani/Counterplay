"""Train an in-round attacker win model from strictly as-of-time states."""

import argparse
from collections import Counter, defaultdict
import math
from pathlib import Path

import numpy as np
import polars as pl
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, log_loss
from sklearn.model_selection import GroupKFold


PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
OOF_OUTPUT_PATH = PROCESSED_DATA_DIR / "models" / "in_round_oof.parquet"
PLAYERS_PER_TEAM = 5
FEATURE_COLUMNS = (
    "attackers_alive",
    "defenders_alive",
    "time_s",
    "planted",
    "time_since_plant_s",
)
IDENTIFIER_COLUMNS = (
    "game_id",
    "series_id",
    "session",
    "round_number",
    "time_s",
)
MONOTONIC_CONSTRAINTS = (1, -1, 0, 0, 0)
EXAMPLE_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "time_s": pl.Float64,
    "attackers_alive": pl.Int64,
    "defenders_alive": pl.Int64,
    "planted": pl.Int8,
    "time_since_plant_s": pl.Float64,
    "target_attacker_win": pl.Int8,
}


def build_in_round_examples(
    games: pl.DataFrame,
    rounds: pl.DataFrame,
    round_start_players: pl.DataFrame,
    player_events: pl.DataFrame,
) -> tuple[pl.DataFrame, dict[str, int]]:
    """Reconstruct active player counts from round start through pre-outcome changes."""
    valid_games = {
        (row["game_id"], row["session"]): row
        for row in games.to_dicts()
        if row["session_valid"]
    }
    roster_by_round = defaultdict(list)
    for row in round_start_players.to_dicts():
        if row["is_active"]:
            roster_by_round[(row["game_id"], row["session"], row["round_number"])].append(row)
    events_by_round = defaultdict(list)
    for row in player_events.to_dicts():
        events_by_round[(row["game_id"], row["session"], row["round_number"])].append(row)

    examples = []
    diagnostics = Counter()
    for round_row in rounds.to_dicts():
        game_key = (round_row["game_id"], round_row["session"])
        if game_key not in valid_games:
            continue
        game = valid_games[game_key]
        if round_row["winner"] not in {game["team_a"], game["team_b"]}:
            continue
        diagnostics["scored_valid_rounds"] += 1
        end_source = round_row.get("round_end_time_source") or "missing"
        diagnostics[f"round_end_time_source_{end_source}"] += 1
        round_key = (*game_key, round_row["round_number"])
        planted_before_outcome = round_row.get("planted_before_outcome")
        if planted_before_outcome is None:
            raise ValueError(f"missing planted_before_outcome for round {round_key}")
        if planted_before_outcome:
            plant_source = round_row.get("plant_time_source") or "missing"
            diagnostics[f"plant_time_source_{plant_source}"] += 1
        for event in events_by_round.get(round_key, []):
            event_source = event.get("t_s_source") or "missing"
            diagnostics[f"player_event_time_source_{event_source}"] += 1
        reason = None
        end_time = round_row["round_end_s"]
        if end_time is None or not math.isfinite(float(end_time)):
            reason = "missing_terminal_time"
        elif end_time <= 0:
            reason = "no_pre_outcome_grid_time"
        end_sequence = round_row["round_end_sequence_number"]
        end_event_index = round_row["round_end_event_index"]
        if reason is None and (end_sequence is None or end_event_index is None):
            reason = "missing_terminal_order"

        start_rows = roster_by_round.get(round_key, [])
        if reason is None and not start_rows:
            reason = "missing_round_start_roster"
        if reason is None:
            player_ids = [row["player_id"] for row in start_rows]
            if (
                any(player_id is None for player_id in player_ids)
                or len(set(player_ids)) != len(player_ids)
                or any(row["team_id"] is None or row["alive"] is None for row in start_rows)
            ):
                reason = "incomplete_round_start_roster"
        team_ids = {game["team_a"], game["team_b"]}
        if reason is None:
            roster_teams = {row["team_id"] for row in start_rows}
            roster_sides = {row["side"] for row in start_rows}
            roster_counts = Counter(row["team_id"] for row in start_rows)
            if roster_teams != team_ids or roster_sides != {"attacker", "defender"}:
                reason = "inconsistent_round_start_roster"
            elif any(count != PLAYERS_PER_TEAM for count in roster_counts.values()):
                reason = "incomplete_round_start_roster"
            elif any(
                (row["team_id"] == round_row["attacking_team"])
                != (row["side"] == "attacker")
                for row in start_rows
            ):
                reason = "inconsistent_round_start_roster"
            elif any(
                sum(
                    bool(row["alive"])
                    for row in start_rows
                    if (row["team_id"] == round_row["attacking_team"]) == is_attacker
                )
                != PLAYERS_PER_TEAM
                for is_attacker in (True, False)
            ):
                reason = "invalid_initial_alive_counts"

        planted = bool(planted_before_outcome)
        plant_time = round_row["plant_time_s"]
        plant_state_available = False
        if reason is None and planted:
            if plant_time is None or not math.isfinite(float(plant_time)):
                reason = "missing_plant_time"
            elif plant_time < 0 or plant_time > end_time:
                reason = "invalid_plant_time"
            elif (
                round_row["plant_sequence_number"] is None
                or round_row["plant_event_index"] is None
            ):
                reason = "missing_plant_order"
            elif (
                (round_row["plant_sequence_number"], round_row["plant_event_index"])
                >= (end_sequence, end_event_index)
            ):
                reason = "plant_after_terminal_event"
            else:
                plant_state_available = plant_time < end_time

        round_events = []
        if reason is None:
            ordered_events = []
            for event in events_by_round.get(round_key, []):
                if event["t_s"] is None or not math.isfinite(float(event["t_s"])):
                    reason = "missing_player_event_time"
                    break
                if event["sequence_number"] is None or event["event_index"] is None:
                    reason = "missing_player_event_order"
                    break
                event_order = (event["sequence_number"], event["event_index"])
                terminal_order = (end_sequence, end_event_index)
                if event_order >= terminal_order:
                    if event["t_s"] < end_time:
                        reason = "player_event_after_terminal_order"
                        break
                    continue
                if event["t_s"] > end_time:
                    reason = "player_event_before_terminal_time"
                    break
                ordered_events.append(event)
            ordered_events.sort(
                key=lambda row: (row["sequence_number"], row["event_index"])
            )
            if any(
                current["t_s"] < previous["t_s"]
                for previous, current in zip(ordered_events, ordered_events[1:])
            ):
                reason = "non_monotonic_player_event_time"
            if reason is None:
                round_events = [
                    event for event in ordered_events if event["t_s"] < end_time
                ]

        alive_by_player = {}
        team_by_player = {}
        if reason is None:
            for row in start_rows:
                alive_by_player[row["player_id"]] = bool(row["alive"])
                team_by_player[row["player_id"]] = row["team_id"]
            for event in round_events:
                player_id = event["player_id"]
                transition = event["transition"]
                if player_id not in alive_by_player:
                    reason = "player_event_not_in_start_roster"
                    break
                if event["team_id"] not in (None, team_by_player[player_id]):
                    reason = "player_event_team_mismatch"
                    break
                if transition == "death":
                    if not alive_by_player[player_id]:
                        reason = "death_without_intervening_revive"
                        break
                    alive_by_player[player_id] = False
                elif transition == "revive_unconfirmed":
                    reason = "unconfirmed_revival_state"
                    break
                elif transition == "revive":
                    if event["alive_after"] is not True:
                        reason = "unconfirmed_revival_state"
                        break
                    alive_by_player[player_id] = True
                else:
                    reason = "unknown_player_transition"
                    break

        if reason is not None:
            diagnostics[reason] += 1
            continue
        if planted and plant_time == end_time:
            diagnostics["plant_at_terminal_time"] += 1

        # Replay verified transitions from the round-start state at observed changes.
        alive_by_player = {row["player_id"]: bool(row["alive"]) for row in start_rows}
        transition_index = 0
        target = int(round_row["winner"] == round_row["attacking_team"])
        initial_attackers_alive = sum(
            alive_by_player[row["player_id"]]
            for row in start_rows
            if row["team_id"] == round_row["attacking_team"]
        )
        initial_defenders_alive = sum(
            alive_by_player[row["player_id"]]
            for row in start_rows
            if row["team_id"] != round_row["attacking_team"]
        )
        examples.append(
            {
                "game_id": round_row["game_id"],
                "series_id": round_row["series_id"],
                "session": round_row["session"],
                "round_number": round_row["round_number"],
                "time_s": 0.0,
                "attackers_alive": int(initial_attackers_alive),
                "defenders_alive": int(initial_defenders_alive),
                "planted": 0,
                "time_since_plant_s": 0.0,
                "target_attacker_win": target,
            }
        )
        sample_times = {float(event["t_s"]) for event in round_events}
        if plant_state_available:
            sample_times.add(float(plant_time))
        valid_sample_times = sorted(
            time for time in sample_times if 0 < time < end_time
        )
        if not valid_sample_times:
            diagnostics["no_observed_state_change"] += 1
        for time_s in valid_sample_times:
            while (
                transition_index < len(round_events)
                and round_events[transition_index]["t_s"] <= time_s
            ):
                event = round_events[transition_index]
                alive_by_player[event["player_id"]] = event["transition"] == "revive"
                transition_index += 1
            attackers_alive = sum(
                alive_by_player[row["player_id"]]
                for row in start_rows
                if row["team_id"] == round_row["attacking_team"]
            )
            defenders_alive = sum(
                alive_by_player[row["player_id"]]
                for row in start_rows
                if row["team_id"] != round_row["attacking_team"]
            )
            is_planted = plant_state_available and plant_time <= time_s
            examples.append(
                {
                    "game_id": round_row["game_id"],
                    "series_id": round_row["series_id"],
                    "session": round_row["session"],
                    "round_number": round_row["round_number"],
                    "time_s": time_s,
                    "attackers_alive": int(attackers_alive),
                    "defenders_alive": int(defenders_alive),
                    "planted": int(is_planted),
                    "time_since_plant_s": float(time_s - plant_time) if is_planted else 0.0,
                    "target_attacker_win": target,
                }
            )
        diagnostics["included_rounds"] += 1

    if not examples:
        raise ValueError(f"no usable in-round states; diagnostics={dict(diagnostics)}")
    diagnostics["examples"] = len(examples)
    return pl.DataFrame(examples, schema=EXAMPLE_SCHEMA), dict(diagnostics)


def _new_in_round_model() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(
        early_stopping=False,
        monotonic_cst=MONOTONIC_CONSTRAINTS,
        random_state=0,
    )


def _mean_calibration_gap(actual: np.ndarray, probability: np.ndarray) -> float:
    gaps = []
    for bin_number in range(10):
        lower = bin_number / 10
        upper = (bin_number + 1) / 10
        in_bin = (probability >= lower) & (
            (probability < upper) if bin_number < 9 else (probability <= upper)
        )
        if in_bin.any():
            gaps.append(abs(float(probability[in_bin].mean() - actual[in_bin].mean())))
    return float(np.mean(gaps)) if gaps else float("nan")


def predict_in_round_oof(examples: pl.DataFrame) -> pl.DataFrame:
    """Train monotonic models on four game folds and predict the fifth."""
    if examples.height == 0:
        raise ValueError("cannot train the in-round model without examples")
    feature_frame = examples.select(FEATURE_COLUMNS)
    if feature_frame.null_count().sum_horizontal().item() > 0:
        raise ValueError("in-round features contain missing values")
    features = feature_frame.to_numpy().astype(np.float64, copy=False)
    if not np.isfinite(features).all():
        raise ValueError("in-round features contain non-finite values")

    target = examples["target_attacker_win"].to_numpy().astype(np.int8, copy=False)
    groups = examples["game_id"].to_numpy()
    if set(np.unique(target)) != {0, 1}:
        raise ValueError("in-round training data must contain both target classes")
    if len(np.unique(groups)) < 5:
        raise ValueError("five-fold GroupKFold requires at least five games")

    probabilities = np.full(examples.height, np.nan, dtype=np.float64)
    base_rates = np.full(examples.height, np.nan, dtype=np.float64)
    fold_ids = np.full(examples.height, -1, dtype=np.int8)
    splitter = GroupKFold(n_splits=5)
    for fold, (train_indices, test_indices) in enumerate(
        splitter.split(features, target, groups)
    ):
        train_games = set(groups[train_indices])
        test_games = set(groups[test_indices])
        if train_games & test_games:
            raise AssertionError("GroupKFold split a game across train and test")
        model = _new_in_round_model()
        model.fit(features[train_indices], target[train_indices])
        probabilities[test_indices] = model.predict_proba(features[test_indices])[:, 1]
        base_rates[test_indices] = target[train_indices].mean()
        fold_ids[test_indices] = fold

    if np.isnan(probabilities).any() or np.isnan(base_rates).any() or (fold_ids < 0).any():
        raise AssertionError("some in-round examples did not receive an OOF prediction")
    return examples.select(IDENTIFIER_COLUMNS).with_columns(
        pl.Series("actual_attacker_win", target),
        pl.Series("oof_probability", probabilities),
        pl.Series("base_rate_probability", base_rates),
        pl.Series("fold", fold_ids),
    )


def run_in_round_oof(
    processed_dir: Path = PROCESSED_DATA_DIR,
    output_path: Path = OOF_OUTPUT_PATH,
) -> tuple[pl.DataFrame, dict[str, float], dict[str, int]]:
    """Build local states, train OOF models, and persist predictions."""
    games = pl.read_parquet(processed_dir / "games.parquet")
    rounds = pl.read_parquet(processed_dir / "rounds.parquet")
    round_start_players = pl.read_parquet(processed_dir / "round_start_players.parquet")
    player_events = pl.read_parquet(processed_dir / "player_events.parquet")
    examples, diagnostics = build_in_round_examples(
        games, rounds, round_start_players, player_events
    )
    predictions = predict_in_round_oof(examples)
    actual = predictions["actual_attacker_win"].to_numpy()
    probability = predictions["oof_probability"].to_numpy()
    baseline = predictions["base_rate_probability"].to_numpy()
    metrics = {
        "observations": float(predictions.height),
        "games": float(predictions["game_id"].n_unique()),
        "accuracy": float(accuracy_score(actual, probability >= 0.5)),
        "log_loss": float(log_loss(actual, probability, labels=[0, 1])),
        "base_rate_log_loss": float(log_loss(actual, baseline, labels=[0, 1])),
        "mean_10_bin_calibration_gap": _mean_calibration_gap(actual, probability),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    predictions.write_parquet(output_path)
    return predictions, metrics, diagnostics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DATA_DIR)
    parser.add_argument("--output", type=Path, default=OOF_OUTPUT_PATH)
    args = parser.parse_args()
    _, metrics, diagnostics = run_in_round_oof(args.processed_dir, args.output)
    for name, value in metrics.items():
        print(f"{name}: {value:.6f}")
    for name, value in sorted(diagnostics.items()):
        print(f"states_{name}: {value}")


if __name__ == "__main__":
    main()