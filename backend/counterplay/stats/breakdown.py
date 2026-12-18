"""Series-level actual/expected rounds and team scouting metrics."""

from collections import defaultdict
import math

import polars as pl


ROUND_KEY_COLUMNS = ("game_id", "session", "round_number")


def _valid_game_index(games: pl.DataFrame) -> dict[tuple[str, int], dict]:
    return {
        (row["game_id"], row["session"]): row
        for row in games.to_dicts()
        if row["session_valid"]
    }


def _scored_rounds(
    games: pl.DataFrame, rounds: pl.DataFrame
) -> tuple[dict[tuple[str, int], dict], list[tuple[dict, dict]]]:
    valid_games = _valid_game_index(games)
    scored = []
    for row in rounds.to_dicts():
        game_key = (row["game_id"], row["session"])
        game = valid_games.get(game_key)
        if game is None or row["winner"] is None:
            continue
        if row["winner"] not in {game["team_a"], game["team_b"]}:
            raise ValueError(f"scored round winner is not a game participant: {game_key}")
        scored.append((row, game))
    if not scored:
        raise ValueError("no scored rounds in valid games")
    return valid_games, scored


def team_series_first_kill_rates(
    games: pl.DataFrame, rounds: pl.DataFrame, kills: pl.DataFrame
) -> pl.DataFrame:
    """Compute each valid team's first-kill rounds divided by all scored rounds."""
    valid_games, scored_round_rows = _scored_rounds(games, rounds)
    scored_round_keys = set()
    totals = {}
    for round_row, game in scored_round_rows:
        round_key = (
            round_row["game_id"],
            round_row["session"],
            round_row["round_number"],
        )
        scored_round_keys.add(round_key)
        for team_id, team_name in (
            (game["team_a"], game["team_a_name"]),
            (game["team_b"], game["team_b_name"]),
        ):
            key = (game["series_id"], team_id)
            metric = totals.setdefault(
                key,
                {
                    "series_id": game["series_id"],
                    "team_id": team_id,
                    "team_name": team_name or team_id,
                    "round_count": 0,
                    "first_kill_count": 0,
                },
            )
            metric["round_count"] += 1

    first_kill_rounds = set()
    for row in kills.to_dicts():
        if not row["first_kill"]:
            continue
        round_key = (row["game_id"], row["session"], row["round_number"])
        if round_key not in scored_round_keys:
            continue
        if round_key in first_kill_rounds:
            raise ValueError(f"multiple canonical first kills in round {round_key}")
        first_kill_rounds.add(round_key)
        game = valid_games[(row["game_id"], row["session"])]
        killer_team_id = row["killer_team_id"]
        if killer_team_id not in {game["team_a"], game["team_b"]}:
            raise ValueError(f"first-kill team is not a game participant: {round_key}")
        totals[(game["series_id"], killer_team_id)]["first_kill_count"] += 1

    rows = []
    for key in sorted(totals):
        row = totals[key]
        if row["round_count"] < 1:
            raise AssertionError(f"team-series has no scored rounds: {key}")
        rows.append(
            {
                **row,
                "first_kill_rate": row["first_kill_count"] / row["round_count"],
            }
        )
    return pl.DataFrame(rows).sort(["series_id", "team_id"])


def _oof_index(
    predictions: pl.DataFrame,
    probability_column: str,
    key_columns: tuple[str, ...],
) -> dict[tuple, dict]:
    required = {*key_columns, probability_column, "fold"}
    missing_columns = required - set(predictions.columns)
    if missing_columns:
        raise ValueError(
            f"OOF predictions missing required columns: {sorted(missing_columns)}"
        )

    indexed = {}
    folds_by_game = defaultdict(set)
    for row in predictions.to_dicts():
        probability = row[probability_column]
        if probability is None or not math.isfinite(float(probability)):
            raise ValueError(f"invalid OOF probability for game {row['game_id']}")
        if not 0 <= probability <= 1:
            raise ValueError(f"OOF probability outside [0, 1] for game {row['game_id']}")
        if row["fold"] is None or row["fold"] < 0:
            raise ValueError(f"missing OOF fold for game {row['game_id']}")
        folds_by_game[row["game_id"]].add(row["fold"])
        key = tuple(row[column] for column in key_columns)
        if key in indexed:
            raise ValueError(f"duplicate OOF prediction key: {key}")
        indexed[key] = row
    split_games = [game_id for game_id, folds in folds_by_game.items() if len(folds) != 1]
    if split_games:
        raise ValueError(f"games appear in multiple OOF folds: {split_games[:5]}")
    return indexed


def _percentile_at_or_below(value: float, population: list[float]) -> float:
    if not population:
        raise ValueError("cannot compute a league percentile from an empty population")
    return 100.0 * sum(item <= value for item in population) / len(population)


def build_series_breakdown(
    series_id: str,
    team_id: str,
    games: pl.DataFrame,
    rounds: pl.DataFrame,
    kills: pl.DataFrame,
    pre_round_oof: pl.DataFrame,
    in_round_oof: pl.DataFrame,
    costliest_limit: int = 5,
) -> dict:
    """Build a team's breakdown using only fold-held-out win probabilities."""
    if costliest_limit < 0:
        raise ValueError("costliest_limit cannot be negative")
    valid_games, scored_round_rows = _scored_rounds(games, rounds)
    pre_predictions = _oof_index(
        pre_round_oof,
        "oof_probability",
        (*ROUND_KEY_COLUMNS, "team_id"),
    )
    in_predictions = _oof_index(
        in_round_oof,
        "oof_probability",
        (*ROUND_KEY_COLUMNS, "time_s"),
    )
    league = team_series_first_kill_rates(games, rounds, kills)
    selected_league_rows = league.filter(
        (pl.col("series_id") == series_id) & (pl.col("team_id") == team_id)
    )
    if selected_league_rows.is_empty():
        raise ValueError(f"team {team_id} has no valid rounds in series {series_id}")
    selected_team_series = selected_league_rows.row(0, named=True)
    league_rates = league["first_kill_rate"].to_list()

    in_predictions_by_round = defaultdict(list)
    for prediction in in_predictions.values():
        key = tuple(prediction[column] for column in ROUND_KEY_COLUMNS)
        in_predictions_by_round[key].append(prediction)

    map_totals = defaultdict(lambda: {"round_count": 0, "actual_rounds": 0, "expected": 0.0})
    costliest = []
    selected_rounds = 0
    for round_row, game in scored_round_rows:
        if game["series_id"] != series_id or team_id not in {game["team_a"], game["team_b"]}:
            continue
        selected_rounds += 1
        round_key = (
            round_row["game_id"],
            round_row["session"],
            round_row["round_number"],
        )
        attacking_team = round_row["attacking_team"]
        prediction_key = (*round_key, attacking_team)
        prediction = pre_predictions.get(prediction_key)
        if prediction is None:
            raise ValueError(f"missing pre-round OOF prediction for {prediction_key}")
        actual_win = int(round_row["winner"] == team_id)
        actual_attacker_win = int(round_row["winner"] == attacking_team)
        if (
            "actual_win" not in prediction
            or prediction["actual_win"] != actual_attacker_win
        ):
            raise ValueError(f"pre-round OOF label disagrees with round result: {prediction_key}")
        attacker_probability = float(prediction["oof_probability"])
        team_probability = (
            attacker_probability if team_id == attacking_team else 1.0 - attacker_probability
        )

        map_name = game["map"]
        totals = map_totals[map_name]
        totals["round_count"] += 1
        totals["actual_rounds"] += actual_win
        totals["expected"] += team_probability

        state_predictions = in_predictions_by_round.get(round_key, [])
        if any(
            state["time_s"] is None or not math.isfinite(float(state["time_s"]))
            for state in state_predictions
        ):
            raise ValueError(f"invalid in-round OOF time for round {round_key}")
        state_predictions = sorted(state_predictions, key=lambda row: row["time_s"])
        if state_predictions and float(state_predictions[0]["time_s"]) != 0.0:
            raise ValueError(f"in-round OOF timeline does not start at t=0: {round_key}")
        timeline = []
        attacking = round_row["attacking_team"] == team_id
        end_time = round_row["round_end_s"]
        previous_time = -math.inf
        for state in state_predictions:
            time_s = state["time_s"]
            if time_s is None or not math.isfinite(float(time_s)) or time_s < previous_time:
                raise ValueError(f"invalid in-round OOF time for round {round_key}")
            if end_time is None or time_s >= end_time:
                raise ValueError(f"in-round prediction is not before round outcome: {round_key}")
            if "actual_attacker_win" not in state or state["actual_attacker_win"] != int(
                round_row["winner"] == round_row["attacking_team"]
            ):
                raise ValueError(f"in-round OOF label disagrees with round result: {round_key}")
            team_probability = (
                float(state["oof_probability"])
                if attacking
                else 1.0 - float(state["oof_probability"])
            )
            timeline.append((float(time_s), team_probability))
            previous_time = time_s

        if not state_predictions:
            continue

        largest_drop = 0.0
        drop_from = timeline[0][1] if timeline else None
        drop_to = drop_from
        drop_time = None
        for (previous_time, previous_probability), (time_s, probability) in zip(
            timeline, timeline[1:]
        ):
            change = probability - previous_probability
            if change < largest_drop:
                largest_drop = change
                drop_from = previous_probability
                drop_to = probability
                drop_time = time_s
        costliest.append(
            {
                "game_id": round_row["game_id"],
                "map": map_name,
                "round_number": round_row["round_number"],
                "actual_win": actual_win,
                "pre_round_win_probability": team_probability,
                "swing_against": -largest_drop,
                "swing_from_probability": drop_from,
                "swing_to_probability": drop_to,
                "swing_time_s": drop_time,
                "in_round_observations": len(state_predictions),
            }
        )

    if selected_rounds == 0:
        raise ValueError(f"team {team_id} has no scored rounds in series {series_id}")
    map_breakdown = [
        {
            "map": map_name,
            "round_count": totals["round_count"],
            "actual_rounds": totals["actual_rounds"],
            "expected_rounds": round(totals["expected"], 2),
        }
        for map_name, totals in sorted(map_totals.items())
    ]
    costliest.sort(
        key=lambda row: (
            -row["swing_against"],
            row["map"],
            row["round_number"],
            row["game_id"],
        )
    )
    return {
        "series_id": series_id,
        "team_id": team_id,
        "team_name": selected_team_series["team_name"],
        "maps": map_breakdown,
        "actual_rounds": sum(row["actual_rounds"] for row in map_breakdown),
        "expected_rounds": round(
            sum(totals["expected"] for totals in map_totals.values()), 2
        ),
        "first_kill_rate": selected_team_series["first_kill_rate"],
        "first_kill_rate_percentile": _percentile_at_or_below(
            selected_team_series["first_kill_rate"], league_rates
        ),
        "league_team_series_count": league.height,
        "costliest_rounds": costliest[:costliest_limit],
    }