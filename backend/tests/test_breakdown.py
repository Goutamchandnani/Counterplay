import polars as pl
import pytest

from counterplay.models.in_round import build_in_round_examples, predict_in_round_oof
from counterplay.models.pre_round import build_pre_round_examples, predict_pre_round_oof
from counterplay.stats.breakdown import (
    build_series_breakdown,
    team_series_first_kill_rates,
)


def _synthetic_breakdown_inputs():
    games = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": 1,
                "session_valid": True,
                "map": map_name,
                "team_a": team_a,
                "team_a_name": team_a,
                "team_b": team_b,
                "team_b_name": team_b,
            }
            for game_id, series_id, map_name, team_a, team_b in (
                ("g1", "s1", "Corrode", "A", "B"),
                ("g2", "s2", "Lotus", "C", "D"),
                ("g3", "s3", "Ascent", "E", "F"),
            )
        ]
    )
    rounds = pl.DataFrame(
        [
            {
                "game_id": "g1",
                "series_id": "s1",
                "session": 1,
                "round_number": 1,
                "attacking_team": "A",
                "winner": "A",
                "round_end_s": 30.0,
            },
            {
                "game_id": "g1",
                "series_id": "s1",
                "session": 1,
                "round_number": 2,
                "attacking_team": "B",
                "winner": "B",
                "round_end_s": 30.0,
            },
            {
                "game_id": "g2",
                "series_id": "s2",
                "session": 1,
                "round_number": 1,
                "attacking_team": "C",
                "winner": "C",
                "round_end_s": 30.0,
            },
            {
                "game_id": "g3",
                "series_id": "s3",
                "session": 1,
                "round_number": 1,
                "attacking_team": "F",
                "winner": "E",
                "round_end_s": 30.0,
            },
        ]
    )
    kills = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "session": 1,
                "round_number": round_number,
                "first_kill": True,
                "killer_team_id": killer_team_id,
            }
            for game_id, round_number, killer_team_id in (
                ("g1", 1, "A"),
                ("g1", 2, "B"),
                ("g2", 1, "C"),
                ("g3", 1, "E"),
            )
        ]
    )
    pre_round = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": 1,
                "round_number": round_number,
                "team_id": team_id,
                "actual_win": actual_win,
                "oof_probability": probability,
                "in_sample_probability": 0.99,
                "fold": fold,
            }
            for game_id, series_id, round_number, fold, team_id, actual_win, probability in (
                ("g1", "s1", 1, 0, "A", 1, 0.8),
                ("g1", "s1", 1, 0, "B", 0, 0.2),
                ("g1", "s1", 2, 0, "A", 0, 0.3),
                ("g1", "s1", 2, 0, "B", 1, 0.7),
                ("g2", "s2", 1, 1, "C", 1, 0.6),
                ("g2", "s2", 1, 1, "D", 0, 0.4),
                ("g3", "s3", 1, 2, "E", 1, 0.9),
                ("g3", "s3", 1, 2, "F", 0, 0.1),
            )
        ]
    )
    in_round = pl.DataFrame(
        [
            {
                "game_id": "g1",
                "series_id": "s1",
                "session": 1,
                "round_number": round_number,
                "time_s": time_s,
                "actual_attacker_win": 1,
                "oof_probability": probability,
                "in_sample_probability": 0.01,
                "fold": 0,
            }
            for round_number, time_s, probability in (
                (1, 0.0, 0.8),
                (1, 5.0, 0.78),
                (1, 10.0, 0.9),
                (2, 0.0, 0.5),
                (2, 5.0, 0.4),
                (2, 10.0, 0.2),
            )
        ]
    )
    return games, rounds, kills, pre_round, in_round


def test_breakdown_uses_oof_probabilities_and_changes_team_perspective():
    games, rounds, kills, pre_round, in_round = _synthetic_breakdown_inputs()

    alpha = build_series_breakdown("s1", "A", games, rounds, kills, pre_round, in_round)
    beta = build_series_breakdown("s1", "B", games, rounds, kills, pre_round, in_round)

    assert alpha["actual_rounds"] == 1
    assert alpha["expected_rounds"] == pytest.approx(1.1)
    assert alpha["maps"] == [
        {"map": "Corrode", "round_count": 2, "actual_rounds": 1, "expected_rounds": 1.1}
    ]
    assert alpha["costliest_rounds"][0]["round_number"] == 1
    assert alpha["costliest_rounds"][0]["swing_against"] == pytest.approx(0.02)
    assert beta["actual_rounds"] == 1
    assert beta["expected_rounds"] == pytest.approx(0.9)
    assert beta["costliest_rounds"][0]["round_number"] == 2
    assert beta["costliest_rounds"][0]["swing_against"] == pytest.approx(0.2)


def test_costliest_swings_start_from_in_round_t0_not_pre_round():
    games, rounds, kills, pre_round, in_round = _synthetic_breakdown_inputs()
    pre_round = pre_round.with_columns(
        pl.when((pl.col("round_number") == 2) & (pl.col("team_id") == "B"))
        .then(0.99)
        .otherwise(pl.col("oof_probability"))
        .alias("oof_probability")
    )

    beta = build_series_breakdown("s1", "B", games, rounds, kills, pre_round, in_round)

    assert beta["costliest_rounds"][0]["round_number"] == 2
    assert beta["costliest_rounds"][0]["swing_against"] == pytest.approx(0.2)
    assert beta["costliest_rounds"][0]["swing_from_probability"] == pytest.approx(0.4)
    assert beta["costliest_rounds"][0]["swing_to_probability"] == pytest.approx(0.2)


def test_round_without_in_round_oof_is_omitted_from_costliest_ranking():
    games, rounds, kills, pre_round, in_round = _synthetic_breakdown_inputs()
    in_round = in_round.filter(pl.col("round_number") == 1)

    breakdown = build_series_breakdown("s1", "B", games, rounds, kills, pre_round, in_round)

    assert [row["round_number"] for row in breakdown["costliest_rounds"]] == [1]
    assert all(row["in_round_observations"] > 0 for row in breakdown["costliest_rounds"])


def test_league_first_kill_population_includes_both_teams_from_every_series():
    games, rounds, kills, pre_round, in_round = _synthetic_breakdown_inputs()

    league = team_series_first_kill_rates(games, rounds, kills)
    alpha = build_series_breakdown("s1", "A", games, rounds, kills, pre_round, in_round)

    assert league.height == 6
    assert league.filter(pl.col("team_id") == "A")["first_kill_rate"][0] == pytest.approx(0.5)
    assert alpha["league_team_series_count"] == league.height
    assert alpha["first_kill_rate_percentile"] == pytest.approx(100 * 4 / 6)
    assert league["first_kill_rate"].min() >= 0
    assert league["first_kill_rate"].max() <= 1
    assert 0 <= alpha["first_kill_rate_percentile"] <= 100


def test_league_first_kill_rates_reject_duplicate_canonical_first_kills():
    games, rounds, kills, _, _ = _synthetic_breakdown_inputs()
    duplicate = kills.filter(
        (pl.col("game_id") == "g1") & (pl.col("round_number") == 1)
    )

    with pytest.raises(ValueError, match="multiple canonical first kills"):
        team_series_first_kill_rates(games, rounds, pl.concat([kills, duplicate]))


def test_league_first_kill_rates_reject_nonparticipant_winners_and_killers():
    games, rounds, kills, _, _ = _synthetic_breakdown_inputs()
    invalid_winner = rounds.with_columns(
        pl.when(pl.col("game_id") == "g1")
        .then(pl.lit("outsider"))
        .otherwise(pl.col("winner"))
        .alias("winner")
    )
    invalid_killer = kills.with_columns(
        pl.when(pl.col("game_id") == "g1")
        .then(pl.lit("outsider"))
        .otherwise(pl.col("killer_team_id"))
        .alias("killer_team_id")
    )

    with pytest.raises(ValueError, match="winner is not a game participant"):
        team_series_first_kill_rates(games, invalid_winner, kills)
    with pytest.raises(ValueError, match="first-kill team is not a game participant"):
        team_series_first_kill_rates(games, rounds, invalid_killer)


def test_breakdown_rejects_non_oof_probability_inputs():
    games, rounds, kills, pre_round, in_round = _synthetic_breakdown_inputs()

    with pytest.raises(ValueError, match="OOF predictions missing"):
        build_series_breakdown(
            "s1",
            "A",
            games,
            rounds,
            kills,
            pre_round.drop("oof_probability"),
            in_round,
        )


@pytest.mark.requires_data
def test_c9_nrg_breakdown_targets_use_oof_predictions(processed_tables):
    games = processed_tables["games"]
    rounds = processed_tables["rounds"]
    kills = processed_tables["kills"]
    pre_examples = build_pre_round_examples(
        games, rounds, processed_tables["economy"]
    )
    pre_oof = predict_pre_round_oof(pre_examples)
    in_examples, _ = build_in_round_examples(
        games,
        rounds,
        processed_tables["round_start_players"],
        processed_tables["player_events"],
    )
    in_oof = predict_in_round_oof(in_examples)
    series_games = games.filter(pl.col("series_id") == "2843069")
    target_game = next(
        row
        for row in series_games.to_dicts()
        if "Cloud9" in {row["team_a_name"], row["team_b_name"]}
    )
    cloud9_id = (
        target_game["team_a"]
        if target_game["team_a_name"] == "Cloud9"
        else target_game["team_b"]
    )

    breakdown = build_series_breakdown(
        "2843069", cloud9_id, games, rounds, kills, pre_oof, in_oof
    )
    nrg_id = (
        target_game["team_a"]
        if target_game["team_a_name"] == "NRG"
        else target_game["team_b"]
    )
    nrg_breakdown = build_series_breakdown(
        "2843069", nrg_id, games, rounds, kills, pre_oof, in_oof
    )

    corrode = next(row for row in breakdown["maps"] if row["map"].casefold() == "corrode")
    assert corrode["actual_rounds"] == 2
    assert 4.5 <= corrode["expected_rounds"] <= 8.5
    assert breakdown["actual_rounds"] == 25
    assert 27 <= breakdown["expected_rounds"] <= 34
    assert breakdown["expected_rounds"] + nrg_breakdown["expected_rounds"] == pytest.approx(
        sum(row["round_count"] for row in breakdown["maps"]), abs=0.01
    )

    league = team_series_first_kill_rates(games, rounds, kills)
    assert breakdown["league_team_series_count"] == league.height
    assert 0 <= breakdown["first_kill_rate_percentile"] <= 100


@pytest.mark.requires_data
def test_breakdown_c9_nrg(processed_tables):
    test_c9_nrg_breakdown_targets_use_oof_predictions(processed_tables)


@pytest.mark.requires_data
def test_percentiles(processed_tables):
    test_c9_nrg_breakdown_targets_use_oof_predictions(processed_tables)