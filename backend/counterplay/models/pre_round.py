"""Train pre-round win probabilities with game-grouped out-of-fold predictions."""

import argparse
from collections import defaultdict
import math
from pathlib import Path

import numpy as np
import polars as pl
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import accuracy_score, log_loss
from sklearn.model_selection import GroupKFold


PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
OOF_OUTPUT_PATH = PROCESSED_DATA_DIR / "models" / "pre_round_oof.parquet"
FEATURE_COLUMNS = (
    "is_attacker",
    "team_money",
    "team_loadout_value",
    "team_net_worth",
    "opponent_money",
    "opponent_loadout_value",
    "opponent_net_worth",
    "team_score_before",
    "opponent_score_before",
)
IDENTIFIER_COLUMNS = (
    "game_id",
    "series_id",
    "session",
    "round_number",
    "team_id",
)


def build_pre_round_examples(
    games: pl.DataFrame, rounds: pl.DataFrame, economy: pl.DataFrame
) -> pl.DataFrame:
    """Build two team-perspective rows per scored round in valid games."""
    valid_games = {
        (row["game_id"], row["session"]): row
        for row in games.to_dicts()
        if row["session_valid"]
    }
    rounds_by_game = defaultdict(list)
    for row in rounds.to_dicts():
        game_key = (row["game_id"], row["session"])
        if game_key not in valid_games:
            continue
        game = valid_games[game_key]
        if row["winner"] not in {game["team_a"], game["team_b"]}:
            raise ValueError(
                f"valid round has no participant winner: {game_key}, round {row['round_number']}"
            )
        if row["attacking_team"] not in {game["team_a"], game["team_b"]}:
            raise ValueError(
                f"valid round has unknown attacking team: {game_key}, round {row['round_number']}"
            )
        rounds_by_game[game_key].append(row)

    economy_by_round_team = {}
    for row in economy.to_dicts():
        game_key = (row["game_id"], row["session"])
        if game_key not in valid_games:
            continue
        key = (*game_key, row["round_number"], row["team_id"])
        if key in economy_by_round_team:
            raise ValueError(f"duplicate round-start economy row: {key}")
        economy_by_round_team[key] = row

    examples = []
    for game_key in sorted(rounds_by_game):
        game = valid_games[game_key]
        team_ids = (game["team_a"], game["team_b"])
        scores = {team_id: 0 for team_id in team_ids}
        game_rounds = sorted(
            rounds_by_game[game_key], key=lambda row: row["round_number"]
        )
        for round_row in game_rounds:
            round_number = round_row["round_number"]
            economy_rows = {
                team_id: economy_by_round_team.get(
                    (*game_key, round_number, team_id)
                )
                for team_id in team_ids
            }
            if any(row is None for row in economy_rows.values()):
                raise ValueError(
                    f"round-start economy missing for {game_key}, round {round_number}"
                )

            for team_id in team_ids:
                opponent_id = team_ids[1] if team_id == team_ids[0] else team_ids[0]
                team_economy = economy_rows[team_id]
                opponent_economy = economy_rows[opponent_id]
                feature_values = (
                    team_economy["money"],
                    team_economy["loadout_value"],
                    team_economy["net_worth"],
                    opponent_economy["money"],
                    opponent_economy["loadout_value"],
                    opponent_economy["net_worth"],
                )
                if any(
                    value is None or not math.isfinite(float(value))
                    for value in feature_values
                ):
                    raise ValueError(
                        f"round-start economy is incomplete for {game_key}, "
                        f"round {round_number}, team {team_id}"
                    )
                side = str(team_economy["side"] or "").casefold()
                is_attacker = float(team_id == round_row["attacking_team"])
                if side not in {"attacker", "defender"}:
                    raise ValueError(
                        f"round-start side missing for {game_key}, round {round_number}, team {team_id}"
                    )
                if (side == "attacker") != bool(is_attacker):
                    raise ValueError(
                        f"round-start side disagrees with attacking team for "
                        f"{game_key}, round {round_number}, team {team_id}"
                    )

                examples.append(
                    {
                        "game_id": game["game_id"],
                        "series_id": round_row["series_id"],
                        "session": round_row["session"],
                        "round_number": round_number,
                        "team_id": team_id,
                        "is_attacker": is_attacker,
                        "team_money": float(team_economy["money"]),
                        "team_loadout_value": float(team_economy["loadout_value"]),
                        "team_net_worth": float(team_economy["net_worth"]),
                        "opponent_money": float(opponent_economy["money"]),
                        "opponent_loadout_value": float(
                            opponent_economy["loadout_value"]
                        ),
                        "opponent_net_worth": float(opponent_economy["net_worth"]),
                        "team_score_before": float(scores[team_id]),
                        "opponent_score_before": float(scores[opponent_id]),
                        "target_win": int(round_row["winner"] == team_id),
                    }
                )
            scores[round_row["winner"]] += 1

    if not examples:
        raise ValueError("no scored rounds in valid games")
    return pl.DataFrame(examples).sort(
        ["game_id", "session", "round_number", "team_id"]
    )


def predict_pre_round_oof(examples: pl.DataFrame) -> pl.DataFrame:
    """Return held-out probabilities; no row is scored by its training model."""
    if examples.height == 0:
        raise ValueError("cannot train the pre-round model without examples")
    feature_frame = examples.select(FEATURE_COLUMNS)
    if feature_frame.null_count().sum_horizontal().item() > 0:
        raise ValueError("pre-round features contain missing values")
    features = feature_frame.to_numpy().astype(np.float64, copy=False)
    if not np.isfinite(features).all():
        raise ValueError("pre-round features contain non-finite values")

    target = examples["target_win"].to_numpy().astype(np.int8, copy=False)
    groups = examples["game_id"].to_numpy()
    if set(np.unique(target)) != {0, 1}:
        raise ValueError("pre-round training data must contain both target classes")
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
        model = HistGradientBoostingClassifier(
            early_stopping=False,
            random_state=0,
        )
        model.fit(features[train_indices], target[train_indices])
        probabilities[test_indices] = model.predict_proba(features[test_indices])[:, 1]
        base_rates[test_indices] = target[train_indices].mean()
        fold_ids[test_indices] = fold

    if np.isnan(probabilities).any() or np.isnan(base_rates).any() or (fold_ids < 0).any():
        raise AssertionError("some pre-round examples did not receive an OOF prediction")
    return examples.select(IDENTIFIER_COLUMNS).with_columns(
        pl.Series("actual_win", target),
        pl.Series("oof_probability", probabilities),
        pl.Series("base_rate_probability", base_rates),
        pl.Series("fold", fold_ids),
    )


def run_pre_round_oof(
    processed_dir: Path = PROCESSED_DATA_DIR,
    output_path: Path = OOF_OUTPUT_PATH,
) -> tuple[pl.DataFrame, dict[str, float]]:
    """Train five held-out models, write OOF predictions, and report metrics."""
    games = pl.read_parquet(processed_dir / "games.parquet")
    rounds = pl.read_parquet(processed_dir / "rounds.parquet")
    economy = pl.read_parquet(processed_dir / "economy.parquet")
    examples = build_pre_round_examples(games, rounds, economy)
    predictions = predict_pre_round_oof(examples)
    actual = predictions["actual_win"].to_numpy()
    probability = predictions["oof_probability"].to_numpy()
    baseline = predictions["base_rate_probability"].to_numpy()
    metrics = {
        "observations": float(predictions.height),
        "games": float(predictions["game_id"].n_unique()),
        "accuracy": float(accuracy_score(actual, probability >= 0.5)),
        "log_loss": float(log_loss(actual, probability, labels=[0, 1])),
        "base_rate_log_loss": float(log_loss(actual, baseline, labels=[0, 1])),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    predictions.write_parquet(output_path)
    return predictions, metrics


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--processed-dir", type=Path, default=PROCESSED_DATA_DIR
    )
    parser.add_argument("--output", type=Path, default=OOF_OUTPUT_PATH)
    args = parser.parse_args()
    _, metrics = run_pre_round_oof(args.processed_dir, args.output)
    for name, value in metrics.items():
        print(f"{name}: {value:.6f}")


if __name__ == "__main__":
    main()