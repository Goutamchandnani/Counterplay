import numpy as np
import polars as pl
import pytest
from sklearn.metrics import log_loss

from counterplay.models.in_round import (
    FEATURE_COLUMNS,
    MONOTONIC_CONSTRAINTS,
    _mean_calibration_gap,
    _new_in_round_model,
    build_in_round_examples,
    predict_in_round_oof,
)


def _round_state_inputs():
    games = pl.DataFrame(
        [
            {
                "game_id": "game-1",
                "session": 1,
                "session_valid": True,
                "team_a": "team-a",
                "team_b": "team-b",
            }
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
                "planted": True,
                "planted_before_outcome": True,
                "plant_time_s": 7.0,
                "round_end_s": 13.0,
                "round_end_sequence_number": 8,
                "round_end_event_index": 0,
                "plant_sequence_number": 6,
                "plant_event_index": 0,
            }
        ]
    )
    start_players = pl.DataFrame(
        [
            {
                "game_id": "game-1",
                "series_id": "series-1",
                "session": 1,
                "round_number": 1,
                "player_id": player_id,
                "team_id": team_id,
                "side": side,
                "is_active": True,
                "alive": True,
            }
            for player_id, team_id, side in (
                *((f"a{index}", "team-a", "attacker") for index in range(1, 6)),
                *((f"d{index}", "team-b", "defender") for index in range(1, 6)),
            )
        ]
    )
    player_events = pl.DataFrame(
        [
            {
                "game_id": "game-1",
                "series_id": "series-1",
                "session": 1,
                "round_number": 1,
                "t_s": time_s,
                "sequence_number": sequence_number,
                "event_index": 0,
                "event_type": event_type,
                "transition": transition,
                "player_id": "a1",
                "team_id": "team-a",
                "alive_after": alive_after,
            }
            for time_s, sequence_number, event_type, transition, alive_after in (
                (5.0, 4, "player-killed-player", "death", False),
                (10.0, 7, "player-selfrevived-player", "revive", True),
                (20.0, 9, "player-killed-player", "death", False),
            )
        ]
    )
    return games, rounds, start_players, player_events


def test_in_round_states_use_asof_events_and_exclude_outcome_time():
    games, rounds, start_players, player_events = _round_state_inputs()

    examples, diagnostics = build_in_round_examples(
        games, rounds, start_players, player_events
    )

    assert examples["time_s"].to_list() == [0.0, 5.0, 7.0, 10.0]
    assert examples["attackers_alive"].to_list() == [5, 4, 4, 5]
    assert examples["defenders_alive"].to_list() == [5, 5, 5, 5]
    assert examples["planted"].to_list() == [0, 0, 1, 1]
    assert examples["time_since_plant_s"].to_list() == [0.0, 0.0, 0.0, 3.0]
    assert examples["target_attacker_win"].to_list() == [1, 1, 1, 1]
    assert diagnostics["included_rounds"] == 1
    assert diagnostics["examples"] == 4


def test_post_round_plant_stays_unplanted_without_dropping_round():
    games, rounds, start_players, player_events = _round_state_inputs()
    rounds = rounds.with_columns(
        pl.lit(False).alias("planted_before_outcome"),
        pl.lit(14.0).alias("plant_time_s"),
    )

    examples, diagnostics = build_in_round_examples(
        games, rounds, start_players, player_events
    )

    assert examples["time_s"].to_list() == [0.0, 5.0, 10.0]
    assert examples["attackers_alive"].to_list() == [5, 4, 5]
    assert examples["planted"].to_list() == [0, 0, 0]
    assert examples["time_since_plant_s"].to_list() == [0.0, 0.0, 0.0]
    assert diagnostics["included_rounds"] == 1


@pytest.mark.parametrize("flag_state", ["missing", "null"])
def test_in_round_builder_rejects_missing_or_null_planted_before_outcome(flag_state):
    games, rounds, start_players, player_events = _round_state_inputs()
    if flag_state == "missing":
        rounds = rounds.drop("planted_before_outcome")
    else:
        rounds = rounds.with_columns(
            pl.lit(None, dtype=pl.Boolean).alias("planted_before_outcome")
        )

    with pytest.raises(ValueError, match="planted_before_outcome"):
        build_in_round_examples(games, rounds, start_players, player_events)


def test_in_round_builder_rejects_unconfirmed_revival():
    games, rounds, start_players, player_events = _round_state_inputs()
    player_events = player_events.with_columns(
        pl.when(pl.col("transition") == "revive")
        .then(pl.lit("revive_unconfirmed"))
        .otherwise(pl.col("transition"))
        .alias("transition"),
        pl.when(pl.col("transition") == "revive")
        .then(None)
        .otherwise(pl.col("alive_after"))
        .alias("alive_after"),
    )

    with pytest.raises(ValueError, match="unconfirmed_revival_state"):
        build_in_round_examples(games, rounds, start_players, player_events)


def test_in_round_builder_rejects_sequence_time_inversions():
    games, rounds, start_players, player_events = _round_state_inputs()
    player_events = player_events.with_columns(
        pl.when(pl.col("sequence_number") == 4)
        .then(10.0)
        .when(pl.col("sequence_number") == 7)
        .then(5.0)
        .otherwise(pl.col("t_s"))
        .alias("t_s"),
    )

    with pytest.raises(ValueError, match="non_monotonic_player_event_time"):
        build_in_round_examples(games, rounds, start_players, player_events)


def test_in_round_builder_rejects_player_events_after_terminal_order():
    games, rounds, start_players, player_events = _round_state_inputs()
    player_events = player_events.with_columns(
        pl.when(pl.col("sequence_number") == 9)
        .then(5.0)
        .otherwise(pl.col("t_s"))
        .alias("t_s")
    )

    with pytest.raises(ValueError, match="player_event_after_terminal_order"):
        build_in_round_examples(games, rounds, start_players, player_events)


def test_in_round_builder_rejects_plants_after_terminal_order():
    games, rounds, start_players, player_events = _round_state_inputs()
    rounds = rounds.with_columns(pl.lit(9).alias("plant_sequence_number"))

    with pytest.raises(ValueError, match="plant_after_terminal_event"):
        build_in_round_examples(games, rounds, start_players, player_events)


def test_in_round_builder_excludes_equal_terminal_time_events_without_dropping_round():
    games, rounds, start_players, player_events = _round_state_inputs()
    player_events = player_events.with_columns(
        pl.when(pl.col("sequence_number") == 7)
        .then(13.0)
        .otherwise(pl.col("t_s"))
        .alias("t_s")
    )

    examples, diagnostics = build_in_round_examples(
        games, rounds, start_players, player_events
    )

    assert examples["time_s"].to_list() == [0.0, 5.0, 7.0]
    assert examples["attackers_alive"].to_list() == [5, 4, 4]
    assert examples["planted"].to_list() == [0, 0, 1]
    assert diagnostics["included_rounds"] == 1


def test_in_round_builder_rejects_incomplete_active_roster():
    games, rounds, start_players, player_events = _round_state_inputs()
    start_players = start_players.filter(pl.col("player_id") != "a5")

    with pytest.raises(ValueError, match="incomplete_round_start_roster"):
        build_in_round_examples(games, rounds, start_players, player_events)


def test_alive_monotonic_constraints_are_configured_and_hold_after_fit():
    rows = []
    for attackers_alive in range(6):
        for defenders_alive in range(6):
            for planted in (0, 1):
                for time_s in (0.0, 30.0):
                    rows.append(
                        {
                            "attackers_alive": attackers_alive,
                            "defenders_alive": defenders_alive,
                            "time_s": time_s,
                            "planted": planted,
                            "time_since_plant_s": time_s if planted else 0.0,
                            "target_attacker_win": int(
                                attackers_alive > defenders_alive
                                or (attackers_alive == defenders_alive and planted == 1)
                            ),
                        }
                    )
    training = pl.DataFrame(rows)
    model = _new_in_round_model()
    assert model.monotonic_cst == MONOTONIC_CONSTRAINTS == (1, -1, 0, 0, 0)
    model.fit(
        training.select(FEATURE_COLUMNS).to_numpy(),
        training["target_attacker_win"].to_numpy(),
    )

    for defenders_alive in range(6):
        attacker_states = pl.DataFrame(
            [
                {
                    "attackers_alive": attackers_alive,
                    "defenders_alive": defenders_alive,
                    "time_s": 30.0,
                    "planted": 1,
                    "time_since_plant_s": 10.0,
                }
                for attackers_alive in range(6)
            ]
        ).select(FEATURE_COLUMNS)
        probabilities = model.predict_proba(attacker_states.to_numpy())[:, 1]
        assert np.all(np.diff(probabilities) >= -1e-12)

    for attackers_alive in range(6):
        defender_states = pl.DataFrame(
            [
                {
                    "attackers_alive": attackers_alive,
                    "defenders_alive": defenders_alive,
                    "time_s": 30.0,
                    "planted": 1,
                    "time_since_plant_s": 10.0,
                }
                for defenders_alive in range(6)
            ]
        ).select(FEATURE_COLUMNS)
        probabilities = model.predict_proba(defender_states.to_numpy())[:, 1]
        assert np.all(np.diff(probabilities) <= 1e-12)


@pytest.mark.requires_data
def test_monotonic(processed_tables):
    examples, _ = build_in_round_examples(
        processed_tables["games"],
        processed_tables["rounds"],
        processed_tables["round_start_players"],
        processed_tables["player_events"],
    )
    model = _new_in_round_model()
    model.fit(
        examples.select(FEATURE_COLUMNS).to_numpy(),
        examples["target_attacker_win"].to_numpy(),
    )

    grid = ((30.0, 0, 0.0), (30.0, 1, 5.0), (90.0, 0, 0.0), (90.0, 1, 60.0))
    for time_s, planted, time_since_plant_s in grid:
        for defenders_alive in range(6):
            attacker_states = pl.DataFrame(
                [
                    {
                        "attackers_alive": attackers_alive,
                        "defenders_alive": defenders_alive,
                        "time_s": time_s,
                        "planted": planted,
                        "time_since_plant_s": time_since_plant_s,
                    }
                    for attackers_alive in range(6)
                ]
            ).select(FEATURE_COLUMNS)
            probabilities = model.predict_proba(attacker_states.to_numpy())[:, 1]
            assert np.all(np.diff(probabilities) >= -1e-12)

        for attackers_alive in range(6):
            defender_states = pl.DataFrame(
                [
                    {
                        "attackers_alive": attackers_alive,
                        "defenders_alive": defenders_alive,
                        "time_s": time_s,
                        "planted": planted,
                        "time_since_plant_s": time_since_plant_s,
                    }
                    for defenders_alive in range(6)
                ]
            ).select(FEATURE_COLUMNS)
            probabilities = model.predict_proba(defender_states.to_numpy())[:, 1]
            assert np.all(np.diff(probabilities) <= 1e-12)


def test_in_round_oof_keeps_games_in_one_fold():
    rows = []
    for game_number in range(5):
        for round_number in range(4):
            for time_s in (0.0, 5.0, 10.0):
                attackers_alive = 5 - round_number
                defenders_alive = 5 - (round_number % 3)
                rows.append(
                    {
                        "game_id": f"game-{game_number}",
                        "series_id": f"series-{game_number}",
                        "session": 1,
                        "round_number": round_number + 1,
                        "time_s": time_s,
                        "attackers_alive": attackers_alive,
                        "defenders_alive": defenders_alive,
                        "planted": int(time_s >= 10.0),
                        "time_since_plant_s": max(time_s - 10.0, 0.0),
                        "target_attacker_win": round_number % 2,
                    }
                )
    examples = pl.DataFrame(rows)

    predictions = predict_in_round_oof(examples)

    assert predictions.height == examples.height
    assert predictions.group_by("game_id").agg(pl.col("fold").n_unique())["fold"].max() == 1
    assert set(predictions["fold"].to_list()) == {0, 1, 2, 3, 4}
    assert predictions["oof_probability"].is_between(0.0, 1.0).all()


def test_ten_bin_calibration_gap_ignores_empty_bins():
    actual = np.array([0, 0, 1, 1], dtype=np.int8)
    probability = np.array([0.1, 0.2, 0.8, 0.9])

    assert _mean_calibration_gap(actual, probability) == pytest.approx(0.15)


@pytest.mark.requires_data
def test_in_round_oof_meets_quality_and_calibration_targets(processed_tables):
    examples, diagnostics = build_in_round_examples(
        processed_tables["games"],
        processed_tables["rounds"],
        processed_tables["round_start_players"],
        processed_tables["player_events"],
    )
    predictions = predict_in_round_oof(examples)
    actual = predictions["actual_attacker_win"].to_numpy()
    probability = predictions["oof_probability"].to_numpy()
    baseline = predictions["base_rate_probability"].to_numpy()
    transition_mask = predictions["time_s"].to_numpy() > 0
    accuracy = float(np.mean((probability >= 0.5) == actual))
    loss = float(log_loss(actual, probability))
    base_rate_loss = float(log_loss(actual, baseline))
    calibration_gap = _mean_calibration_gap(actual, probability)
    transition_actual = actual[transition_mask]
    transition_probability = probability[transition_mask]
    transition_baseline = baseline[transition_mask]
    transition_accuracy = float(
        np.mean((transition_probability >= 0.5) == transition_actual)
    )
    transition_loss = float(
        log_loss(transition_actual, transition_probability, labels=[0, 1])
    )
    transition_base_rate_loss = float(
        log_loss(transition_actual, transition_baseline, labels=[0, 1])
    )
    transition_calibration_gap = _mean_calibration_gap(
        transition_actual, transition_probability
    )
    print(f"in-round diagnostics: {diagnostics}")
    print(
        "in-round OOF metrics (all rows, ungated): "
        f"observations={predictions.height}, games={predictions['game_id'].n_unique()}, "
        f"accuracy={accuracy:.6f}, log_loss={loss:.6f}, "
        f"base_rate_log_loss={base_rate_loss:.6f}, "
        f"10_bin_calibration_gap={calibration_gap:.6f}"
    )
    print(
        "in-round OOF metrics (transition rows, gated): "
        f"observations={int(transition_mask.sum())}, "
        f"accuracy={transition_accuracy:.6f}, log_loss={transition_loss:.6f}, "
        f"base_rate_log_loss={transition_base_rate_loss:.6f}, "
        f"10_bin_calibration_gap={transition_calibration_gap:.6f}"
    )
    assert predictions.group_by("game_id").agg(pl.col("fold").n_unique())["fold"].max() == 1
    assert transition_mask.any()
    assert transition_accuracy >= 0.75
    assert transition_loss <= 0.46
    assert transition_loss < transition_base_rate_loss
    assert transition_calibration_gap <= 0.07


@pytest.mark.requires_data
def test_model_quality(processed_tables):
    test_in_round_oof_meets_quality_and_calibration_targets(processed_tables)


@pytest.mark.requires_data
def test_calibration(processed_tables):
    test_in_round_oof_meets_quality_and_calibration_targets(processed_tables)