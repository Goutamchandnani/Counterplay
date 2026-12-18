from datetime import date, datetime, timezone

import polars as pl
import pytest

from counterplay.maps import game_to_minimap
from counterplay.stats.stress_test import (
    _match_candidate_rounds,
    _wilson_interval,
    run_stress_test,
    validate_request,
)


def _request(**overrides):
    values = {
        "map_name": "Lotus",
        "team": "Cloud9",
        "opponent": "NRG",
        "planned_side": "attack",
        "site": "B",
        "plant_time_window": (40.0, 65.0),
    }
    values.update(overrides)
    return validate_request(**values)


def _matching_tables(round_specs):
    series_dates = {
        "previous-day": "2025-01-01",
        "same-day-earlier": "2025-01-02",
        "selected": "2025-01-02",
        "equal-time": "2025-01-02",
        "later-time": "2025-01-02",
        "later-day": "2025-01-03",
        "missing-start": "2025-01-02",
        "missing-date": None,
        "naive-start": "2025-01-02",
        "date-time-conflict": "2025-01-01",
    }
    start_times = {
        "previous-day": "2025-01-01T22:00:00Z",
        "same-day-earlier": "2025-01-02T09:59:00Z",
        "selected": "2025-01-02T10:00:00Z",
        "equal-time": "2025-01-02T10:00:00Z",
        "later-time": "2025-01-02T10:01:00Z",
        "later-day": "2025-01-03T08:00:00Z",
        "missing-start": None,
        "missing-date": "2025-01-02T09:58:00Z",
        "naive-start": "2025-01-02T09:30:00",
        "date-time-conflict": "2025-01-02T10:02:00Z",
    }
    series = pl.DataFrame(
        [
            {"series_id": series_id, "date": date_value}
            for series_id, date_value in series_dates.items()
        ]
    )
    games = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": 1,
                "session_valid": game_id != "g-invalid-session",
                "map": "Ascent" if game_id == "g-wrong-map" else "Lotus",
                "team_a": "nrg-id",
                "team_a_name": "NRG",
                "team_b": "other-id",
                "team_b_name": "Other",
                "started_at": start_times[series_id],
            }
            for game_id, series_id, *_ in round_specs
        ]
    )
    games = pl.concat(
        [
            games,
            pl.DataFrame(
                [
                    {
                        "game_id": "g-request-identities",
                        "series_id": "previous-day",
                        "session": 1,
                        "session_valid": True,
                        "map": "Lotus",
                        "team_a": "cloud9-id",
                        "team_a_name": "Cloud9",
                        "team_b": "nrg-id",
                        "team_b_name": "NRG",
                        "started_at": "2025-01-01T22:00:00Z",
                    }
                ]
            ),
        ],
        how="vertical_relaxed",
    )
    rounds = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": 1,
                "round_number": round_number,
                "attacking_team": attacking_team,
                "winner": winner,
                "planted_before_outcome": planted_before_outcome,
                "plant_site": site,
                "plant_time_s": plant_time_s,
            }
            for (
                game_id,
                series_id,
                round_number,
                attacking_team,
                winner,
                planted_before_outcome,
                site,
                plant_time_s,
            ) in round_specs
        ]
    )
    return games, rounds, series


def _round_spec(
    game_id,
    series_id,
    round_number=1,
    attacking_team="other-id",
    winner="other-id",
    planted_before_outcome=True,
    site="B",
    plant_time_s=50.0,
):
    return (
        game_id,
        series_id,
        round_number,
        attacking_team,
        winner,
        planted_before_outcome,
        site,
        plant_time_s,
    )


def test_matching_uses_map_opposite_side_site_and_inclusive_window():
    specs = [
        _round_spec("g-lower", "previous-day", plant_time_s=40.0),
        _round_spec("g-upper", "same-day-earlier", plant_time_s=65.0),
        _round_spec("g-too-early", "previous-day", 2, plant_time_s=39.9),
        _round_spec("g-too-late", "previous-day", 3, plant_time_s=65.1),
        _round_spec("g-missing-time", "previous-day", 4, plant_time_s=None),
        _round_spec("g-wrong-site", "previous-day", 5, site="A"),
        _round_spec("g-post-round", "previous-day", 6, planted_before_outcome=False),
        _round_spec("g-opponent-attacks", "previous-day", 7, attacking_team="nrg-id"),
        _round_spec("g-wrong-winner", "previous-day", 8, winner="not-a-participant"),
        _round_spec("g-wrong-map", "previous-day", 9),
        _round_spec("g-invalid-session", "previous-day", 10),
    ]
    games, rounds, series = _matching_tables(specs)
    request = _request()

    matched = _match_candidate_rounds(games, rounds, series, request)

    assert [row["game_id"] for row in matched] == ["g-lower", "g-upper"]
    assert [row["plan_side_won"] for row in matched] == [True, True]


def test_plan_side_outcome_is_defender_perspective_when_planned_side_is_defense():
    specs = [
        _round_spec(
            "g-nrg-attack", "previous-day", attacking_team="nrg-id", winner="other-id"
        ),
        _round_spec(
            "g-nrg-attack-loss",
            "same-day-earlier",
            2,
            attacking_team="nrg-id",
            winner="nrg-id",
        ),
    ]
    games, rounds, series = _matching_tables(specs)

    matched = _match_candidate_rounds(
        games, rounds, series, _request(planned_side="defense")
    )

    assert [row["game_id"] for row in matched] == ["g-nrg-attack", "g-nrg-attack-loss"]
    assert [row["plan_side_won"] for row in matched] == [True, False]


def test_no_window_keeps_missing_plant_time_and_markers_do_not_filter():
    specs = [_round_spec("g-no-time", "previous-day", plant_time_s=None)]
    games, rounds, series = _matching_tables(specs)
    request = _request(
        plant_time_window=None,
        markers=({"kind": "route", "points": [{"x": -1000, "y": -1000}]},),
    )

    matched = _match_candidate_rounds(games, rounds, series, request)

    assert len(matched) == 1
    assert matched[0]["game_id"] == "g-no-time"


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"team": "Unknown"}, "unknown team"),
        ({"opponent": "Unknown"}, "unknown opponent"),
        ({"team": "cloud9-id", "opponent": "Cloud9"}, "different teams"),
    ],
)
def test_matching_rejects_unknown_or_aliased_team_identities(overrides, message):
    games, rounds, series = _matching_tables(
        [_round_spec("g-identity", "previous-day")]
    )

    with pytest.raises(ValueError, match=message):
        _match_candidate_rounds(games, rounds, series, _request(**overrides))


def test_selected_series_cutoff_excludes_same_equal_later_and_ambiguous_chronology():
    specs = [
        _round_spec("g-previous-day", "previous-day"),
        _round_spec("g-same-day-earlier", "same-day-earlier", 2),
        _round_spec("g-selected", "selected", 3),
        _round_spec("g-equal-time", "equal-time", 4),
        _round_spec("g-later-time", "later-time", 5),
        _round_spec("g-later-day", "later-day", 6),
        _round_spec("g-missing-start", "missing-start", 7),
        _round_spec("g-missing-date", "missing-date", 8),
        _round_spec("g-naive-start", "naive-start", 9),
        _round_spec("g-date-time-conflict", "date-time-conflict", 10),
    ]
    games, rounds, series = _matching_tables(specs)
    later_selected_game = games.filter(pl.col("game_id") == "g-selected").with_columns(
        pl.lit("g-selected-later-map").alias("game_id"),
        pl.lit("2025-01-02T11:00:00Z").alias("started_at"),
    )
    games = pl.concat([games, later_selected_game])

    matched = _match_candidate_rounds(
        games, rounds, series, _request(selected_series_id="selected")
    )

    assert [row["game_id"] for row in matched] == [
        "g-previous-day",
        "g-same-day-earlier",
    ]


def test_selected_series_with_ambiguous_cutoff_fails_closed():
    specs = [_round_spec("g-selected", "selected")]
    games, rounds, series = _matching_tables(specs)
    games = games.with_columns(pl.lit(None, dtype=pl.String).alias("started_at"))

    with pytest.raises(ValueError, match="selected series chronology is ambiguous"):
        _match_candidate_rounds(
            games, rounds, series, _request(selected_series_id="selected")
        )


def test_wilson():
    lower, upper = _wilson_interval(7, 16)

    assert lower == pytest.approx(0.23, abs=0.01)
    assert upper == pytest.approx(0.67, abs=0.01)
    assert _wilson_interval(0, 0) == (None, None)


@pytest.mark.parametrize(
    ("opponent_round_count", "expected_low_sample"), [(7, True), (8, False)]
)
def test_low_sample_flag(opponent_round_count, expected_low_sample):
    specs = [
        _round_spec(
            f"g-small-{index + 1}",
            "previous-day",
            index + 1,
            winner="other-id" if index % 2 == 0 else "nrg-id",
        )
        for index in range(opponent_round_count)
    ]
    games, rounds, series = _matching_tables(specs)
    games = pl.concat(
        [
            games,
            pl.DataFrame(
                [
                    {
                        "game_id": "g-league-only",
                        "series_id": "previous-day",
                        "session": 1,
                        "session_valid": True,
                        "map": "Lotus",
                        "team_a": "other-id",
                        "team_a_name": "Other",
                        "team_b": "league-id",
                        "team_b_name": "League",
                        "started_at": "2025-01-01T22:00:00Z",
                    },
                    {
                        "game_id": "g-league-wrong-site",
                        "series_id": "previous-day",
                        "session": 1,
                        "session_valid": True,
                        "map": "Lotus",
                        "team_a": "other-id",
                        "team_a_name": "Other",
                        "team_b": "league-id",
                        "team_b_name": "League",
                        "started_at": "2025-01-01T22:00:00Z",
                    },
                ]
            ),
        ],
        how="vertical_relaxed",
    )
    rounds = pl.concat(
        [
            rounds,
            pl.DataFrame(
                [
                    {
                        "game_id": "g-league-only",
                        "series_id": "previous-day",
                        "session": 1,
                        "round_number": 1,
                        "attacking_team": "other-id",
                        "winner": "other-id",
                        "planted_before_outcome": True,
                        "plant_site": "B",
                        "plant_time_s": 55.0,
                    },
                    {
                        "game_id": "g-league-wrong-site",
                        "series_id": "previous-day",
                        "session": 1,
                        "round_number": 1,
                        "attacking_team": "other-id",
                        "winner": "other-id",
                        "planted_before_outcome": True,
                        "plant_site": "A",
                        "plant_time_s": 55.0,
                    },
                ]
            ),
        ],
        how="vertical_relaxed",
    )
    snapshots = pl.DataFrame(
        schema={
            "game_id": pl.String,
            "session": pl.Int64,
            "round_number": pl.Int64,
            "team_id": pl.String,
            "player_id": pl.String,
            "x": pl.Float64,
            "y": pl.Float64,
        }
    )
    kills = pl.DataFrame(
        schema={
            "game_id": pl.String,
            "session": pl.Int64,
            "round_number": pl.Int64,
            "killer_x": pl.Float64,
            "killer_y": pl.Float64,
            "victim_x": pl.Float64,
            "victim_y": pl.Float64,
        }
    )

    result = run_stress_test(games, rounds, series, snapshots, kills, _request())

    expected_wins = sum(index % 2 == 0 for index in range(opponent_round_count))
    assert result["n"] == opponent_round_count
    assert result["wins"] == expected_wins
    assert result["win_rate"] == pytest.approx(expected_wins / opponent_round_count)
    assert result["low_sample"] is expected_low_sample
    assert result["league_baseline"]["n"] == opponent_round_count + 1
    assert result["league_baseline"]["wins"] == expected_wins + 1
    if expected_low_sample:
        assert result["fallback"]["source"] == "league_baseline"
        assert result["fallback"]["n"] == result["league_baseline"]["n"]
    else:
        assert result["fallback"] is None


def test_spatial_results_transform_only_observed_defenders_and_kill_positions():
    specs = [
        _round_spec(
            "g-spatial",
            "previous-day",
            attacking_team="nrg-id",
            winner="other-id",
        )
    ]
    games, rounds, series = _matching_tables(specs)
    snapshots = pl.DataFrame(
        [
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "team_id": "other-id",
                "player_id": "defender-1",
                "alive": True,
                "x": 1000.0,
                "y": 2000.0,
            },
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "team_id": "other-id",
                "player_id": "defender-dead",
                "alive": False,
                "x": 1100.0,
                "y": 2100.0,
            },
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "team_id": "other-id",
                "player_id": "defender-missing",
                "alive": False,
                "x": None,
                "y": 2000.0,
            },
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "team_id": "nrg-id",
                "player_id": "attacker-1",
                "alive": True,
                "x": 3000.0,
                "y": 4000.0,
            },
        ]
    )
    kills = pl.DataFrame(
        [
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "grid_event_id": "kill-event-1",
                "occurred_at": "2025-01-01T22:01:00Z",
                "t_s": 30.0,
                "killer_id": "killer-1",
                "killer_team_id": "nrg-id",
                "victim_id": "victim-1",
                "victim_team_id": "other-id",
                "killer_x": 1200.0,
                "killer_y": 2200.0,
                "victim_x": None,
                "victim_y": 2300.0,
            },
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "grid_event_id": "kill-event-2",
                "occurred_at": "2025-01-01T22:01:05Z",
                "t_s": 55.0,
                "killer_id": "killer-2",
                "killer_team_id": "other-id",
                "victim_id": "victim-2",
                "victim_team_id": "nrg-id",
                "killer_x": 1400.0,
                "killer_y": 2400.0,
                "victim_x": 1500.0,
                "victim_y": 2500.0,
            },
            {
                "game_id": "g-spatial",
                "series_id": "previous-day",
                "session": 1,
                "round_number": 1,
                "grid_event_id": "kill-event-post-round",
                "occurred_at": "2025-01-01T22:02:30Z",
                "t_s": 91.0,
                "killer_id": "killer-after-round",
                "killer_team_id": "nrg-id",
                "victim_id": "victim-after-round",
                "victim_team_id": "other-id",
                "killer_x": 1600.0,
                "killer_y": 2600.0,
                "victim_x": 1700.0,
                "victim_y": 2700.0,
            },
        ]
    )
    rounds = rounds.with_columns(pl.lit(80.0).alias("round_end_s"))
    marker = {"kind": "route", "points": [{"x": 5.0, "y": 6.0}]}
    request = _request(planned_side="defense", markers=(marker,))

    result = run_stress_test(games, rounds, series, snapshots, kills, request)

    assert result["n"] == 1
    assert [row["player_id"] for row in result["defender_positions"]] == ["defender-1"]
    defender = result["defender_positions"][0]
    assert defender["source"] == "plant_snapshot"
    assert (
        defender["game_id"],
        defender["round_number"],
        defender["plant_time_s"],
    ) == ("g-spatial", 1, 50.0)
    assert (
        defender["minimap_x"],
        defender["minimap_y"],
    ) == pytest.approx(
        game_to_minimap(1000.0, 2000.0, "Lotus")
    )
    assert len(result["kill_locations"]) == 3
    killer_location, post_plant_killer, post_plant_victim = (
        result["kill_locations"]
    )
    assert (
        killer_location["event_id"],
        killer_location["time_s"],
        killer_location["player_id"],
    ) == ("kill-event-1", 30.0, "killer-1")
    assert killer_location["phase"] == "pre_plant"
    assert (
        killer_location["killer_team_id"],
        killer_location["victim_team_id"],
        killer_location["killer_side"],
        killer_location["victim_side"],
    ) == ("nrg-id", "other-id", "attacker", "defender")
    assert (
        killer_location["minimap_x"],
        killer_location["minimap_y"],
    ) == pytest.approx(
        game_to_minimap(1200.0, 2200.0, "Lotus")
    )
    assert (
        post_plant_killer["event_id"],
        post_plant_killer["time_s"],
        post_plant_killer["player_id"],
        post_plant_killer["position_role"],
    ) == ("kill-event-2", 55.0, "killer-2", "killer")
    assert post_plant_killer["phase"] == "post_plant"
    assert (
        post_plant_killer["killer_team_id"],
        post_plant_killer["victim_team_id"],
        post_plant_killer["killer_side"],
        post_plant_killer["victim_side"],
    ) == ("other-id", "nrg-id", "defender", "attacker")
    assert post_plant_victim["phase"] == "post_plant"
    assert post_plant_victim["player_id"] == "victim-2"
    assert {
        location["event_id"] for location in result["kill_locations"]
    } == {"kill-event-1", "kill-event-2"}
    assert (
        post_plant_victim["minimap_x"],
        post_plant_victim["minimap_y"],
    ) == pytest.approx(
        game_to_minimap(1500.0, 2500.0, "Lotus")
    )
    assert result["markers"] == [marker]
    assert result["metadata"]["markers_filter_rounds"] is False
    assert "planted_before_outcome=true" in result["metadata"]["matching_rule"]
    caveats = result["metadata"]["sample_caveats"]
    assert any("failed executes" in caveat for caveat in caveats)
    assert any("against all teams" in caveat for caveat in caveats)
    assert any("per game" in caveat for caveat in caveats)


@pytest.mark.requires_data
def test_lotus_nrg(processed_tables):
    tables = processed_tables
    request = validate_request("Lotus", "Cloud9", "NRG", "attack", "B")

    result = run_stress_test(
        tables["games"],
        tables["rounds"],
        tables["series"],
        tables["plant_snapshots"],
        tables["kills"],
        request,
    )
    baseline = result["league_baseline"]
    print(
        "Lotus B attack vs NRG defense: "
        f"wins={result['wins']}, n={result['n']}, "
        f"rate={result['win_rate']:.4f}, "
        f"Wilson95={result['wilson_95_ci']}, "
        f"league={baseline['wins']}/{baseline['n']} ({baseline['win_rate']:.4f})"
    )

    assert abs(result["wins"] - 7) <= 2
    assert 13 <= result["n"] <= 19
    assert result["low_sample"] is False
    assert baseline["n"] > 0
    assert baseline["win_rate"] == pytest.approx(0.60, abs=0.10)


@pytest.mark.requires_data
def test_no_leakage(processed_tables):
    tables = processed_tables
    selected_series_id = "2843069"
    request = validate_request(
        "Lotus", "Cloud9", "NRG", "attack", "B", selected_series_id=selected_series_id
    )
    without_cutoff = validate_request("Lotus", "Cloud9", "NRG", "attack", "B")
    selected_series = tables["series"].filter(
        pl.col("series_id") == selected_series_id
    )
    selected_dates = selected_series["date"].unique().to_list()
    assert len(selected_dates) == 1 and selected_dates[0] is not None
    selected_date = date.fromisoformat(selected_dates[0])
    selected_games = tables["games"].filter(
        (pl.col("series_id") == selected_series_id)
        & pl.col("session_valid")
    )
    def aware_utc(value):
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)

    def parsed_date(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError:
                return None
        return None

    selected_starts = [
        aware_utc(value) for value in selected_games["started_at"].to_list()
    ]
    assert selected_starts
    assert all(value is not None for value in selected_starts)
    cutoff_started_at = min(selected_starts)

    def round_keys(rows):
        return {
            (row["game_id"], row["session"], row["round_number"])
            for row in rows
        }

    def is_later_row(row):
        if row["series_id"] == selected_series_id:
            return False
        row_date = parsed_date(row["series_date"])
        row_started_at = aware_utc(row["game_started_at"])
        return (
            row_date is not None and row_date > selected_date
        ) or (row_started_at is not None and row_started_at >= cutoff_started_at)

    for all_opponents in (False, True):
        earlier_rows = _match_candidate_rounds(
            tables["games"],
            tables["rounds"],
            tables["series"],
            without_cutoff,
            all_opponents=all_opponents,
        )
        cutoff_rows = _match_candidate_rounds(
            tables["games"],
            tables["rounds"],
            tables["series"],
            request,
            all_opponents=all_opponents,
        )
        earlier_keys = round_keys(earlier_rows)
        cutoff_keys = round_keys(cutoff_rows)
        assert cutoff_keys <= earlier_keys
        assert all(row["series_id"] != selected_series_id for row in cutoff_rows)
        cutoff_starts = [aware_utc(row["game_started_at"]) for row in cutoff_rows]
        assert all(
            start is not None and start < cutoff_started_at for start in cutoff_starts
        )
        assert all(
            parsed_date(row["series_date"]) is not None
            and parsed_date(row["series_date"]) <= selected_date
            for row in cutoff_rows
        )

        removed_rows = [
            row
            for row in earlier_rows
            if (row["game_id"], row["session"], row["round_number"])
            not in cutoff_keys
        ]
        assert removed_rows
        assert any(is_later_row(row) for row in removed_rows)

        if not all_opponents:
            assert (len(earlier_rows), len(cutoff_rows)) == (15, 10)
            print(
                "Selected-series cutoff opponent Lotus B matches: "
                f"{len(earlier_rows)} -> {len(cutoff_rows)}"
            )


@pytest.mark.parametrize(
    "overrides, message",
    [
        ({"planned_side": "mid"}, "planned_side"),
        ({"site": "Unknown"}, "site"),
        ({"plant_time_window": (65.0, 40.0)}, "plant_time_window"),
        ({"plant_time_window": (40.0, float("nan"))}, "plant_time_window"),
        ({"team": "NRG", "opponent": "nrg"}, "different teams"),
    ],
)
def test_request_validation_rejects_invalid_values(overrides, message):
    with pytest.raises(ValueError, match=message):
        _request(**overrides)