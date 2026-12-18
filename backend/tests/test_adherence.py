import polars as pl
import pytest

from counterplay.stats.adherence import (
    RULE_IDS,
    _select_valid_rounds,
    build_adherence_scorecard,
    evaluate_round_rules,
    round_identifier,
    rule_catalog,
    validate_plan,
)


TEAM = "team-a"
OPPONENT = "team-b"
PLAN = validate_plan("B", (40.0, 65.0))
GAME = {
    "game_id": "game-1",
    "series_id": "series-1",
    "session": 1,
    "session_valid": True,
    "team_a": TEAM,
    "team_a_name": "Team A",
    "team_b": OPPONENT,
    "team_b_name": "Team B",
    "map": "Lotus",
}
ROUND = {
    "game_id": "game-1",
    "series_id": "series-1",
    "session": 1,
    "round_number": 1,
    "attacking_team": TEAM,
    "winner": TEAM,
    "planted_before_outcome": True,
    "plant_site": "B",
    "plant_site_source": "planter_event",
    "plant_site_in_region": True,
    "plant_time_s": 40.0,
    "round_end_s": 80.0,
}


def _score(
    *,
    round_overrides=None,
    kills=(),
    player_events=(),
    plant_snapshots=(),
    team_id=TEAM,
    plan=PLAN,
):
    round_row = {**ROUND, **(round_overrides or {})}
    return evaluate_round_rules(
        round_row,
        GAME,
        team_id,
        plan=plan,
        kills=kills,
        player_events=player_events,
        plant_snapshots=plant_snapshots,
    )


def _kill(
    *,
    killer_id="enemy-1",
    killer_team_id=OPPONENT,
    victim_id="player-1",
    victim_team_id=TEAM,
    t_s=10.0,
    first_kill=False,
):
    return {
        "killer_id": killer_id,
        "killer_team_id": killer_team_id,
        "victim_id": victim_id,
        "victim_team_id": victim_team_id,
        "t_s": t_s,
        "first_kill": first_kill,
    }


def _plant_snapshot(attacker_alive=5, defender_alive=4):
    return [
        {
            "player_id": f"a{index}",
            "team_id": TEAM,
            "alive": index <= attacker_alive,
        }
        for index in range(1, 6)
    ] + [
        {
            "player_id": f"d{index}",
            "team_id": OPPONENT,
            "alive": index <= defender_alive,
        }
        for index in range(1, 6)
    ]


def test_plan_catalog_has_seven_stable_evidence_backed_rules():
    rules = rule_catalog(PLAN)

    assert tuple(rule["rule_id"] for rule in rules) == RULE_IDS
    assert all(rule["evidence"] for rule in rules)
    assert rules[0]["parameters"] == {
        "site": "B",
        "plant_time_window_s": [40.0, 65.0],
    }


@pytest.mark.parametrize(
    "round_overrides, expected",
    [
        ({"plant_time_s": 40.0}, "met"),
        ({"plant_time_s": 65.0}, "met"),
        ({"plant_time_s": 65.01}, "missed"),
        ({"plant_site": "A"}, "missed"),
        ({"planted_before_outcome": False}, "missed"),
        ({"planted_before_outcome": None}, "not_applicable"),
        ({"plant_site": None}, "not_applicable"),
        ({"plant_time_s": None}, "not_applicable"),
        ({"plant_site_in_region": False}, "not_applicable"),
        ({"plant_site_in_region": None}, "not_applicable"),
        ({"plant_site_source": "nearest_outside_region"}, "not_applicable"),
        ({"attacking_team": OPPONENT}, "not_applicable"),
    ],
)
def test_target_site_window_status_and_inclusive_boundaries(round_overrides, expected):
    assert _score(round_overrides=round_overrides)[
        "target_site_plant_window"
    ]["status"] == expected


@pytest.mark.parametrize(
    "planted, expected",
    [(True, "met"), (False, "missed"), (None, "not_applicable")],
)
def test_plant_before_outcome_statuses(planted, expected):
    result = _score(round_overrides={"planted_before_outcome": planted})
    assert result["plant_before_outcome"]["status"] == expected


def test_plant_before_outcome_is_not_applicable_on_defense():
    result = _score(round_overrides={"attacking_team": OPPONENT})
    assert result["plant_before_outcome"]["status"] == "not_applicable"


@pytest.mark.parametrize(
    "kills, expected",
    [
        ([_kill(killer_team_id=TEAM, victim_team_id=OPPONENT, first_kill=True)], "met"),
        ([_kill(first_kill=True)], "missed"),
        ([], "not_applicable"),
        (
            [
                _kill(killer_team_id=TEAM, victim_team_id=OPPONENT, first_kill=True),
                _kill(first_kill=True),
            ],
            "not_applicable",
        ),
        ([_kill(killer_team_id=None, first_kill=True)], "not_applicable"),
    ],
)
def test_opening_duel_statuses(kills, expected):
    assert _score(kills=kills)["opening_duel_control"]["status"] == expected


@pytest.mark.parametrize(
    "death_times, round_end, expected, count",
    [
        ([20.0], 80.0, "met", 1),
        ([20.0, 20.0], 80.0, "missed", 2),
        ([10.0, 10.0], 10.0, "missed", 2),
        ([20.01, 30.0], 80.0, "met", 0),
        ([], 80.0, "met", 0),
    ],
)
def test_early_survival_counts_deaths_inclusive_of_window_and_round_end(
    death_times, round_end, expected, count
):
    events = [
        {"transition": "death", "team_id": TEAM, "t_s": time_s}
        for time_s in death_times
    ]

    result = _score(
        round_overrides={"round_end_s": round_end}, player_events=events
    )["early_survival"]

    assert result["status"] == expected
    assert result["evidence"]["early_death_count"] == count


@pytest.mark.parametrize(
    "round_overrides, events, reason",
    [
        ({"round_end_s": None}, [], "round-end"),
        (
            {},
            [{"transition": "death", "team_id": TEAM, "t_s": None}],
            "timestamp",
        ),
        (
            {},
            [{"transition": "death", "team_id": None, "t_s": 5.0}],
            "team identity",
        ),
    ],
)
def test_early_survival_fails_closed_for_incomplete_timing(
    round_overrides, events, reason
):
    result = _score(
        round_overrides=round_overrides, player_events=events
    )["early_survival"]
    assert result["status"] == "not_applicable"
    assert reason in result["reason"]


def test_early_survival_uses_the_configured_limit():
    plan = validate_plan("B", (40, 65), max_early_deaths=2)
    events = [
        {"transition": "death", "team_id": TEAM, "t_s": time_s}
        for time_s in (5.0, 10.0)
    ]
    assert _score(player_events=events, plan=plan)["early_survival"]["status"] == "met"


def test_trade_discipline_accepts_the_inclusive_three_second_and_round_end_boundary():
    kills = [
        _kill(killer_id="enemy-1", victim_id="player-1", t_s=10.0),
        _kill(
            killer_id="player-2",
            killer_team_id=TEAM,
            victim_id="enemy-1",
            victim_team_id=OPPONENT,
            t_s=13.0,
        ),
    ]

    result = _score(round_overrides={"round_end_s": 13.0}, kills=kills)[
        "trade_discipline"
    ]

    assert result["status"] == "met"
    assert result["evidence"]["deaths"] == [
        {"player_id": "player-1", "death_time_s": 10.0, "traded": True}
    ]


@pytest.mark.parametrize(
    "kills, round_end, expected",
    [
        (
            [
                _kill(t_s=10.0),
                _kill(
                    killer_id="player-2",
                    killer_team_id=TEAM,
                    victim_id="enemy-1",
                    victim_team_id=OPPONENT,
                    t_s=13.001,
                ),
            ],
            80.0,
            "missed",
        ),
        ([_kill(t_s=10.0)], 80.0, "missed"),
        (
            [
                _kill(t_s=10.0),
                _kill(
                    killer_id="player-2",
                    killer_team_id=TEAM,
                    victim_id="enemy-1",
                    victim_team_id=OPPONENT,
                    t_s=13.0,
                ),
            ],
            12.0,
            "missed",
        ),
        (
            [_kill(killer_team_id=TEAM, victim_team_id=OPPONENT, t_s=10.0)],
            80.0,
            "not_applicable",
        ),
        ([], 80.0, "not_applicable"),
        ([_kill(t_s=None)], 80.0, "not_applicable"),
        ([_kill(killer_id=None)], 80.0, "not_applicable"),
        ([_kill(t_s=10.0)], None, "not_applicable"),
    ],
)
def test_trade_discipline_statuses_and_incomplete_evidence(kills, round_end, expected):
    result = _score(round_overrides={"round_end_s": round_end}, kills=kills)
    assert result["trade_discipline"]["status"] == expected


@pytest.mark.parametrize(
    "round_overrides, expected",
    [
        ({"planted_before_outcome": True, "winner": TEAM}, "met"),
        ({"planted_before_outcome": True, "winner": OPPONENT}, "missed"),
        ({"planted_before_outcome": False}, "not_applicable"),
        ({"planted_before_outcome": None}, "not_applicable"),
        ({"planted_before_outcome": True, "winner": None}, "not_applicable"),
        ({"planted_before_outcome": True, "attacking_team": OPPONENT}, "not_applicable"),
    ],
)
def test_post_plant_conversion_statuses(round_overrides, expected):
    result = _score(round_overrides=round_overrides)
    assert result["post_plant_conversion"]["status"] == expected


@pytest.mark.parametrize(
    "round_overrides, snapshots, expected",
    [
        ({"winner": TEAM}, _plant_snapshot(), "met"),
        ({"winner": OPPONENT}, _plant_snapshot(), "missed"),
        ({"winner": TEAM}, _plant_snapshot(4, 4), "not_applicable"),
        ({"winner": TEAM}, _plant_snapshot()[:-1], "not_applicable"),
        (
            {"winner": TEAM},
            _plant_snapshot()[:-1] + [_plant_snapshot()[-2]],
            "not_applicable",
        ),
        ({"planted_before_outcome": False}, _plant_snapshot(), "not_applicable"),
        ({"attacking_team": OPPONENT}, _plant_snapshot(), "not_applicable"),
    ],
)
def test_plant_time_man_advantage_statuses_and_snapshot_requirements(
    round_overrides, snapshots, expected
):
    result = _score(
        round_overrides=round_overrides, plant_snapshots=snapshots
    )["plant_time_man_advantage"]
    assert result["status"] == expected


def test_round_selection_uses_valid_game_team_perspective_and_stable_keys():
    games = pl.DataFrame(
        [
            GAME,
            {**GAME, "game_id": "invalid", "session_valid": False},
        ]
    )
    rounds = pl.DataFrame(
        [
            ROUND,
            {**ROUND, "game_id": "invalid", "round_number": 2},
            {**ROUND, "round_number": 3, "winner": OPPONENT},
        ]
    )

    selected = _select_valid_rounds(games, rounds, "Team A", series_id="series-1")

    assert [row["team_won"] for row in selected] == [True, False]
    assert round_identifier(selected[0]["round"]) == {
        "game_id": "game-1",
        "session": 1,
        "round_number": 1,
    }


def test_round_selection_rejects_unknown_team_and_series():
    games = pl.DataFrame([GAME])
    rounds = pl.DataFrame([ROUND])

    with pytest.raises(ValueError, match="unknown team"):
        _select_valid_rounds(games, rounds, "Unknown")
    with pytest.raises(ValueError, match="has no valid games"):
        _select_valid_rounds(games, rounds, TEAM, series_id="missing-series")


def test_round_selection_rejects_ambiguous_team_and_nonparticipant_series_scope():
    ambiguous_game = {
        **GAME,
        "team_a_name": "Shared Name",
        "team_b_name": "Shared Name",
    }
    games = pl.DataFrame(
        [
            GAME,
            {
                **GAME,
                "game_id": "game-2",
                "series_id": "series-2",
                "team_a": "team-c",
                "team_a_name": "Team C",
                "team_b": "team-d",
                "team_b_name": "Team D",
            },
        ]
    )
    rounds = pl.DataFrame([ROUND])

    with pytest.raises(ValueError, match="ambiguous team identity"):
        _select_valid_rounds(
            pl.DataFrame([ambiguous_game]), rounds, "Shared Name"
        )
    with pytest.raises(ValueError, match="did not play"):
        _select_valid_rounds(games, rounds, "Team C", series_id="series-1")


def test_scorecard_aggregates_rule_denominators_conditional_wins_and_round_details():
    rounds = pl.DataFrame(
        [
            ROUND,
            {
                **ROUND,
                "round_number": 2,
                "winner": OPPONENT,
                "planted_before_outcome": False,
                "plant_site": None,
                "plant_time_s": None,
            },
        ]
    )
    kills = pl.DataFrame(
        [
            {
                **_kill(
                    killer_id="player-1",
                    killer_team_id=TEAM,
                    victim_id="enemy-1",
                    victim_team_id=OPPONENT,
                    first_kill=True,
                ),
                "game_id": "game-1",
                "series_id": "series-1",
                "session": 1,
                "round_number": 1,
            }
        ]
    )

    scorecard = build_adherence_scorecard(
        pl.DataFrame([GAME]),
        rounds,
        kills,
        pl.DataFrame(),
        pl.DataFrame(),
        team="Team A",
        plan=PLAN,
        series_id="series-1",
    )
    rules = {rule["rule_id"]: rule for rule in scorecard["rules"]}
    target_rule = rules["target_site_plant_window"]
    opening_rule = rules["opening_duel_control"]

    assert scorecard["rounds_scored"] == 2
    assert target_rule["met_count"] == 1
    assert target_rule["missed_count"] == 1
    assert target_rule["not_applicable_count"] == 0
    assert target_rule["applicable_n"] == 2
    assert target_rule["adherence_rate"] == 0.5
    assert target_rule["win_rate_when_met"] == {
        "wins": 1,
        "denominator": 1,
        "rate": 1.0,
    }
    assert target_rule["win_rate_when_missed"] == {
        "wins": 0,
        "denominator": 1,
        "rate": 0.0,
    }
    assert [row["status"] for row in target_rule["round_results"]] == [
        "met",
        "missed",
    ]
    assert all(
        rule["met_count"]
        + rule["missed_count"]
        + rule["not_applicable_count"]
        == scorecard["rounds_scored"]
        for rule in scorecard["rules"]
    )
    assert all(
        rule["win_rate_when_met"]["denominator"] == rule["met_count"]
        and rule["win_rate_when_missed"]["denominator"] == rule["missed_count"]
        for rule in scorecard["rules"]
    )
    assert [row["round_number"] for row in opening_rule["round_results"]] == [1, 2]
    assert opening_rule["round_results"][1]["status"] == "not_applicable"


def test_scorecard_returns_null_rates_for_zero_applicable_rounds():
    defense_round = {**ROUND, "attacking_team": OPPONENT, "winner": TEAM}

    scorecard = build_adherence_scorecard(
        pl.DataFrame([GAME]),
        pl.DataFrame([defense_round]),
        pl.DataFrame(),
        pl.DataFrame(),
        pl.DataFrame(),
        team=TEAM,
        plan=PLAN,
        series_id="series-1",
    )
    target_rule = next(
        rule
        for rule in scorecard["rules"]
        if rule["rule_id"] == "target_site_plant_window"
    )

    assert target_rule["applicable_n"] == 0
    assert target_rule["adherence_rate"] is None
    assert target_rule["win_rate_when_met"] == {
        "wins": 0,
        "denominator": 0,
        "rate": None,
    }
    assert target_rule["win_rate_when_missed"]["rate"] is None
    assert target_rule["round_results"][0]["status"] == "not_applicable"


def test_scorecard_with_no_selected_rounds_returns_empty_null_metrics():
    scorecard = build_adherence_scorecard(
        pl.DataFrame([GAME]),
        pl.DataFrame([ROUND]),
        pl.DataFrame(),
        pl.DataFrame(),
        pl.DataFrame(),
        team=TEAM,
        plan=PLAN,
        map_name="Ascent",
    )

    assert scorecard["rounds_scored"] == 0
    assert all(
        rule["applicable_n"] == 0
        and rule["adherence_rate"] is None
        and rule["round_results"] == []
        for rule in scorecard["rules"]
    )


@pytest.mark.requires_data
def test_cloud9_lotus_target_plant_rule_reports_computed_denominator(processed_tables):
    scorecard = build_adherence_scorecard(
        processed_tables["games"],
        processed_tables["rounds"],
        processed_tables["kills"],
        processed_tables["player_events"],
        processed_tables["plant_snapshots"],
        team="Cloud9",
        map_name="Lotus",
        plan=PLAN,
    )
    rule = next(
        rule
        for rule in scorecard["rules"]
        if rule["rule_id"] == "target_site_plant_window"
    )

    print(
        "Cloud9 Lotus plant B 40–65s adherence: "
        f"{rule['met_count']}/{rule['applicable_n']} applicable rounds; "
        f"{rule['not_applicable_count']} not applicable; "
        f"rate={rule['adherence_rate']}"
    )
    assert scorecard["rounds_scored"] > 0
    assert rule["applicable_n"] == rule["met_count"] + rule["missed_count"]
    assert "applicable_n" in rule
    assert rule["adherence_rate"] is not None
    assert rule["adherence_rate"] <= 0.10


@pytest.mark.requires_data
def test_cloud9_full_series_scorecard_is_attributed_to_cloud9(processed_tables):
    scorecard = build_adherence_scorecard(
        processed_tables["games"],
        processed_tables["rounds"],
        processed_tables["kills"],
        processed_tables["player_events"],
        processed_tables["plant_snapshots"],
        team="Cloud9",
        series_id="2843069",
        plan=PLAN,
    )

    assert scorecard["rounds_scored"] > 0
    assert scorecard["team"] == "Cloud9"
    assert scorecard["team_ids"]
    assert len(scorecard["rules"]) == len(RULE_IDS)
    assert all(
        len(rule["round_results"]) == scorecard["rounds_scored"]
        for rule in scorecard["rules"]
    )
    assert all(
        result["team_id"] in scorecard["team_ids"]
        for rule in scorecard["rules"]
        for result in rule["round_results"]
    )


@pytest.mark.requires_data
def test_sentinels_valid_series_scorecard_uses_team_perspective(processed_tables):
    sentinels_games = processed_tables["games"].filter(
        pl.col("session_valid")
        & (
            (pl.col("team_a_name").str.to_lowercase() == "sentinels")
            | (pl.col("team_b_name").str.to_lowercase() == "sentinels")
        )
    ).sort(["series_id", "game_number"])
    assert sentinels_games.height > 0
    series_id = str(sentinels_games[0, "series_id"])

    scorecard = build_adherence_scorecard(
        processed_tables["games"],
        processed_tables["rounds"],
        processed_tables["kills"],
        processed_tables["player_events"],
        processed_tables["plant_snapshots"],
        team="Sentinels",
        series_id=series_id,
        plan=PLAN,
    )

    assert scorecard["rounds_scored"] > 0
    assert scorecard["team_ids"]
    assert all(
        result["team_id"] in scorecard["team_ids"]
        for rule in scorecard["rules"]
        for result in rule["round_results"]
    )


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"plant_time_window": (65, 40)}, "ordered"),
        ({"plant_time_window": (float("nan"), 65)}, "finite"),
        ({"max_early_deaths": -1}, "non-negative"),
        ({"trade_window_s": float("inf")}, "finite"),
    ],
)
def test_plan_validation_rejects_invalid_thresholds(overrides, message):
    arguments = {"target_site": "B", "plant_time_window": (40, 65)}
    arguments.update(overrides)
    with pytest.raises(ValueError, match=message):
        validate_plan(**arguments)