import polars as pl
import pytest

from counterplay.models.pre_round import (
    FEATURE_COLUMNS,
    build_pre_round_examples,
    predict_pre_round_oof,
)


def _synthetic_inputs():
    games = pl.DataFrame(
        [
            {
                "game_id": "game-1",
                "session": 1,
                "session_valid": True,
                "team_a": "team-a",
                "team_b": "team-b",
            },
            {
                "game_id": "invalid-game",
                "session": 1,
                "session_valid": False,
                "team_a": "team-c",
                "team_b": "team-d",
            },
        ]
    )
    rounds = pl.DataFrame(
        [
            {
                "game_id": "game-1",
                "series_id": "series-1",
                "session": 1,
                "round_number": 1,
                "attacking_team": "team-a",
                "winner": "team-a",
            },
            {
                "game_id": "game-1",
                "series_id": "series-1",
                "session": 1,
                "round_number": 2,
                "attacking_team": "team-b",
                "winner": "team-a",
            },
            {
                "game_id": "invalid-game",
                "series_id": "series-invalid",
                "session": 1,
                "round_number": 1,
                "attacking_team": "team-c",
                "winner": None,
            },
        ]
    )
    economy = pl.DataFrame(
        [
            {
                "game_id": "game-1",
                "session": 1,
                "round_number": round_number,
                "team_id": team_id,
                "side": side,
                "money": money,
                "loadout_value": money * 2,
                "net_worth": money * 3,
            }
            for round_number, team_id, side, money in (
                (1, "team-a", "attacker", 500),
                (1, "team-b", "defender", 300),
                (2, "team-a", "defender", 600),
                (2, "team-b", "attacker", 600),
            )
        ]
    )
    return games, rounds, economy


def test_pre_round_examples_use_perspective_and_prior_score_only():
    games, rounds, economy = _synthetic_inputs()

    examples = build_pre_round_examples(games, rounds, economy)

    assert examples.height == 4
    round_two = {
        row["team_id"]: row
        for row in examples.filter(pl.col("round_number") == 2).to_dicts()
    }
    assert round_two["team-a"]["is_attacker"] == 0.0
    assert round_two["team-b"]["is_attacker"] == 1.0
    assert round_two["team-a"]["team_score_before"] == 1.0
    assert round_two["team-a"]["opponent_score_before"] == 0.0
    assert round_two["team-a"]["target_win"] == 1
    assert round_two["team-b"]["target_win"] == 0
    assert "invalid-game" not in examples["game_id"].to_list()


def test_pre_round_examples_reject_missing_round_start_economy():
    games, rounds, economy = _synthetic_inputs()
    economy = economy.filter(
        ~((pl.col("round_number") == 2) & (pl.col("team_id") == "team-b"))
    )

    with pytest.raises(ValueError, match="round-start economy missing"):
        build_pre_round_examples(games, rounds, economy)


def test_pre_round_examples_reject_missing_economy_values():
    games, rounds, economy = _synthetic_inputs()
    economy = economy.with_columns(
        pl.when(pl.col("team_id") == "team-a")
        .then(None)
        .otherwise(pl.col("money"))
        .alias("money")
    )

    with pytest.raises(ValueError, match="economy is incomplete"):
        build_pre_round_examples(games, rounds, economy)


def test_pre_round_oof_predictions_keep_each_game_in_one_fold():
    rows = []
    for game_number in range(5):
        for team_index in range(2):
            rows.append(
                {
                    "game_id": f"game-{game_number}",
                    "series_id": f"series-{game_number}",
                    "session": 1,
                    "round_number": 1,
                    "team_id": f"team-{team_index}",
                    "is_attacker": float(team_index == 0),
                    "team_money": float(500 + game_number * 10),
                    "team_loadout_value": float(1000 + game_number * 10),
                    "team_net_worth": float(1500 + game_number * 10),
                    "opponent_money": float(500 - game_number * 10),
                    "opponent_loadout_value": float(1000 - game_number * 10),
                    "opponent_net_worth": float(1500 - game_number * 10),
                    "team_score_before": float(game_number),
                    "opponent_score_before": float(4 - game_number),
                    "target_win": team_index,
                }
            )
    examples = pl.DataFrame(rows)

    predictions = predict_pre_round_oof(examples)

    assert predictions.height == examples.height
    assert predictions.group_by("game_id").agg(pl.col("fold").n_unique())["fold"].max() == 1
    assert set(predictions["fold"].to_list()) == {0, 1, 2, 3, 4}
    assert predictions["oof_probability"].is_between(0.0, 1.0).all()
    assert predictions["base_rate_probability"].is_between(0.0, 1.0).all()


@pytest.mark.requires_data
def test_pre_round_oof_covers_every_valid_team_round(processed_tables):
    examples = build_pre_round_examples(
        processed_tables["games"],
        processed_tables["rounds"],
        processed_tables["economy"],
    )

    predictions = predict_pre_round_oof(examples)

    valid_game_keys = {
        (row["game_id"], row["session"])
        for row in processed_tables["games"].filter(pl.col("session_valid")).to_dicts()
    }
    valid_round_count = processed_tables["rounds"].filter(
        pl.struct("game_id", "session").map_elements(
            lambda value: (value["game_id"], value["session"]) in valid_game_keys,
            return_dtype=pl.Boolean,
        )
    ).height
    assert examples.height == valid_round_count * 2
    assert predictions.height == examples.height
    assert predictions["oof_probability"].is_between(0.0, 1.0).all()
    assert predictions.group_by("game_id").agg(pl.col("fold").n_unique())["fold"].max() == 1


def test_feature_columns_exclude_outcome_fields():
    assert "winner" not in FEATURE_COLUMNS
    assert "score_a" not in FEATURE_COLUMNS
    assert "score_b" not in FEATURE_COLUMNS