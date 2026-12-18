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
    games: pl.DataFrame, rounds: pl.DataFrame, series_id: str | None = None
) -> tuple[dict[tuple[str, int], dict], list[tuple[dict, dict]]]:
    if series_id is not None:
        games = games.filter(pl.col("series_id") == series_id)
        rounds = rounds.filter(pl.col("series_id") == series_id)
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
    valid_games = games.filter(pl.col("session_valid").fill_null(False)).select(
        "game_id",
        "session",
        "series_id",
        "team_a",
        "team_a_name",
        "team_b",
        "team_b_name",
    )
    scored_rounds = (
        rounds.filter(pl.col("winner").is_not_null())
        .select("game_id", "session", "round_number", "winner")
        .join(valid_games, on=["game_id", "session"], how="inner")
    )
    if scored_rounds.is_empty():
        raise ValueError("no scored rounds in valid games")

    invalid_winners = scored_rounds.filter(
        (pl.col("winner") != pl.col("team_a")).fill_null(True)
        & (pl.col("winner") != pl.col("team_b")).fill_null(True)
    )
    if not invalid_winners.is_empty():
        row = invalid_winners.select("game_id", "session").row(0)
        raise ValueError(f"scored round winner is not a game participant: {row}")

    team_rounds = pl.concat(
        [
            scored_rounds.select(
                "series_id",
                pl.col("team_a").alias("team_id"),
                pl.col("team_a_name").alias("team_name"),
            ),
            scored_rounds.select(
                "series_id",
                pl.col("team_b").alias("team_id"),
                pl.col("team_b_name").alias("team_name"),
            ),
        ],
        how="vertical",
    )
    team_totals = team_rounds.group_by("series_id", "team_id").agg(
        pl.len().alias("round_count"),
        pl.col("team_name").first().alias("team_name"),
    )
    team_totals = team_totals.with_columns(
        pl.when(pl.col("team_name").is_null() | (pl.col("team_name") == ""))
        .then(pl.col("team_id"))
        .otherwise(pl.col("team_name"))
        .alias("team_name")
    )

    round_keys = ["game_id", "session", "round_number"]
    round_participants = scored_rounds.select(
        *round_keys, "series_id", "team_a", "team_b"
    )
    first_kills = (
        kills.filter(pl.col("first_kill").fill_null(False))
        .select(*round_keys, "killer_team_id")
        .join(round_participants, on=round_keys, how="inner")
    )
    duplicate_first_kills = first_kills.group_by(*round_keys).len().filter(
        pl.col("len") > 1
    )
    if not duplicate_first_kills.is_empty():
        round_key = duplicate_first_kills.select(*round_keys).row(0)
        raise ValueError(f"multiple canonical first kills in round {round_key}")

    invalid_killers = first_kills.filter(
        (pl.col("killer_team_id") != pl.col("team_a")).fill_null(True)
        & (pl.col("killer_team_id") != pl.col("team_b")).fill_null(True)
    )
    if not invalid_killers.is_empty():
        row = invalid_killers.select(*round_keys).row(0)
        raise ValueError(f"first-kill team is not a game participant: {row}")

    first_kill_totals = (
        first_kills.select(
            "series_id", pl.col("killer_team_id").alias("team_id")
        )
        .group_by("series_id", "team_id")
        .len()
        .rename({"len": "first_kill_count"})
    )
    return (
        team_totals.join(first_kill_totals, on=["series_id", "team_id"], how="left")
        .with_columns(pl.col("first_kill_count").fill_null(0))
        .with_columns(
            (pl.col("first_kill_count") / pl.col("round_count")).alias(
                "first_kill_rate"
            )
        )
        .select(
            "series_id",
            "team_id",
            "team_name",
            "round_count",
            "first_kill_count",
            "first_kill_rate",
        )
        .sort(["series_id", "team_id"])
    )


def _oof_index(
    predictions: pl.DataFrame,
    probability_column: str,
    key_columns: tuple[str, ...],
    series_id: str | None = None,
) -> dict[tuple, dict]:
    required = {*key_columns, probability_column, "fold"}
    missing_columns = required - set(predictions.columns)
    if missing_columns:
        raise ValueError(
            f"OOF predictions missing required columns: {sorted(missing_columns)}"
        )

    if series_id is not None:
        if "series_id" not in predictions.columns:
            raise ValueError("OOF predictions missing required columns: ['series_id']")
        predictions = predictions.filter(pl.col("series_id") == series_id)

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
    valid_games, scored_round_rows = _scored_rounds(games, rounds, series_id)
    pre_predictions = _oof_index(
        pre_round_oof,
        "oof_probability",
        (*ROUND_KEY_COLUMNS, "team_id"),
        series_id,
    )
    in_predictions = _oof_index(
        in_round_oof,
        "oof_probability",
        (*ROUND_KEY_COLUMNS, "time_s"),
        series_id,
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