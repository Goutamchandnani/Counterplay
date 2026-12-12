import csv
import json

import polars as pl
import zstandard

from counterplay.ingest.parse import _elapsed_seconds_with_source
from counterplay.ingest.run import TABLE_NAMES, _write_full_ingest
from counterplay.maps import site_regions


def _write_csv(path, fieldnames, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_round_elapsed_time_source_reports_timestamp_and_clock_fallbacks():
    clock = {"currentSeconds": 90, "ticksBackwards": True}
    origin = (100.0, True)

    assert _elapsed_seconds_with_source(110.0, 100.0, clock, origin) == (
        10.0,
        "occurred_at",
    )
    assert _elapsed_seconds_with_source(None, None, clock, origin) == (
        10.0,
        "game_clock",
    )
    assert _elapsed_seconds_with_source(None, None, None, None) == (
        None,
        "unavailable",
    )


def _write_feed(
    path,
    series_id,
    game_id,
    plant_x,
    plant_y,
    defuser_position=None,
    plant_after_end=False,
):
    players = []
    teams = [
        {"id": "team-a", "side": "attacker", "players": []},
        {"id": "team-b", "side": "defender", "players": []},
    ]
    for team_index, team in enumerate(teams):
        for player_index in range(5):
            player_id = f"{series_id}-p{team_index}-{player_index}"
            player = {
                "id": player_id,
                "position": {
                    "x": plant_x + player_index,
                    "y": plant_y + team_index * 100,
                },
                "alive": True,
            }
            players.append(player)
            team["players"].append(player)
    bench_id = f"{series_id}-bench"
    teams[0]["players"].append(
        {
            "id": bench_id,
            "position": {"x": plant_x - 100, "y": plant_y},
            "alive": False,
            "participationStatus": "inactive",
        }
    )
    plant_teams = [
        {
            "id": team["id"],
            "players": [
                {"id": player["id"], "position": player["position"]}
                for player in team["players"]
            ],
        }
        for team in teams
    ]

    envelopes = [
        {"sequenceNumber": 1, "occurredAt": "2025-01-01T00:00:00Z", "events": [{"type": "grid-started-feed"}]},
        {
            "sequenceNumber": 2,
            "occurredAt": "2025-01-01T00:00:01Z",
            "events": [{"type": "series-started-game", "target": {"id": game_id}}],
        },
        {
            "sequenceNumber": 3,
            "occurredAt": "2025-01-01T00:00:02Z",
            "events": [
                {
                    "type": "game-started-round",
                    "actor": {"id": game_id, "type": "game", "state": {"teams": teams}},
                    "target": {"id": "round-1", "type": "round"},
                },
                {"type": "round-ended-freezetime", "target": {"id": "round-1"}},
                {
                    "type": "game-set-gameClock",
                    "actor": {
                        "id": game_id,
                        "type": "game",
                        "state": {"clock": {"currentSeconds": 100, "ticksBackwards": True}},
                    },
                },
            ],
        },
        {
            "sequenceNumber": 4,
            "occurredAt": "2025-01-01T00:00:05Z",
            "events": [
                {
                    "id": f"{series_id}-kill",
                    "type": "player-killed-player",
                    "actor": {
                        "id": players[5]["id"],
                        "state": {
                            "teamId": "team-b",
                            "game": {"position": players[5]["position"]},
                            "round": {"firstKill": True},
                        },
                    },
                    "target": {
                        "id": players[1]["id"],
                        "state": {
                            "teamId": "team-a",
                            "game": {"position": players[1]["position"]},
                        },
                    },
                }
            ],
        },
        {
            "sequenceNumber": 5,
            "occurredAt": (
                "2025-01-01T00:00:25Z"
                if plant_after_end
                else "2025-01-01T00:00:10Z"
            ),
            "events": [
                {
                    "id": f"{series_id}-plant",
                    "type": "team-completed-plantBomb",
                    "actor": {
                        "id": "team-a",
                        "type": "team",
                        "state": {"game": {}, "round": {}, "side": "attacker"},
                    },
                    "target": {"type": "plantBomb"},
                    "includesFullState": False,
                    "seriesState": {"games": [{"id": game_id, "teams": plant_teams}]},
                },
                {
                    "type": "game-set-gameClock",
                    "actor": {
                        "id": game_id,
                        "type": "game",
                        "state": {"clock": {"currentSeconds": 45, "ticksBackwards": True}},
                    },
                },
            ],
        },
        {
            "sequenceNumber": 8 if defuser_position is not None else 7,
            "occurredAt": "2025-01-01T00:00:20Z",
            "events": [
                {
                    "type": "team-won-round",
                    "actor": {"id": "team-a", "state": {"round": {"winType": "opponentEliminated"}}},
                    "target": {"id": "round-1"},
                }
            ],
        },
    ]
    revive_sequence = 7 if defuser_position is not None else 6
    envelopes.insert(
        -1,
        {
            "sequenceNumber": revive_sequence,
            "occurredAt": "2025-01-01T00:00:15Z",
            "events": [
                {
                    "type": "player-selfrevived-player",
                    "actor": {
                        "id": players[1]["id"],
                        "type": "player",
                        "state": {
                            "teamId": "team-a",
                            "game": {"alive": True},
                        },
                    },
                    "target": {
                        "id": players[1]["id"],
                        "type": "player",
                        "state": {
                            "teamId": "team-a",
                            "game": {"alive": True},
                        },
                    },
                }
            ],
        },
    )
    if defuser_position is not None:
        envelopes.insert(
            -2,
            {
                "sequenceNumber": 6,
                "occurredAt": "2025-01-01T00:00:11Z",
                "events": [
                    {
                        "type": "player-completed-beginDefuseBomb",
                        "actor": {
                            "id": f"{series_id}-defuser",
                            "type": "player",
                            "state": {
                                "game": {
                                    "position": {
                                        "x": defuser_position[0],
                                        "y": defuser_position[1],
                                    }
                                }
                            },
                        },
                    }
                ],
            },
        )
    with zstandard.open(path, "wt", encoding="utf-8") as stream:
        for envelope in envelopes:
            envelope["seriesId"] = series_id
            stream.write(json.dumps(envelope) + "\n")


def test_full_ingest_processes_series_and_assigns_cached_named_sites(tmp_path, capsys):
    root = tmp_path / "starter"
    (root / "val").mkdir(parents=True)
    (root / "meta").mkdir()
    (root / "val-ability-supplements").mkdir()
    series_rows = []
    game_rows = []
    site_a, site_b = site_regions("Ascent")
    test_plants = (
        ("s1", site_b.center_x, site_b.center_y, (site_b.center_x + 10, site_b.center_y), False),
        ("s2", site_b.center_x + 100, site_b.center_y, None, False),
        ("s3", site_a.center_x, site_a.center_y, None, False),
        ("s4", 0, 0, None, False),
        ("s5", site_a.center_x + site_a.radius + 100, site_a.center_y, None, False),
        ("s6", site_a.center_x, site_a.center_y, None, True),
    )
    for index, (series_id, plant_x, plant_y, defuser_position, plant_after_end) in enumerate(test_plants, start=1):
        game_id = f"game-{series_id}"
        feed_path = root / "val" / f"events_{series_id}_grid.jsonl.zst"
        supplement_path = root / "val-ability-supplements" / f"{series_id}.jsonl.zst"
        _write_feed(
            feed_path,
            series_id,
            game_id,
            plant_x,
            plant_y,
            defuser_position,
            plant_after_end,
        )
        with zstandard.open(supplement_path, "wb"):
            pass
        series_rows.append(
            {
                "series_id": series_id,
                "event": "Test event",
                "stage": "Final",
                "teams": "Team A vs Team B",
                "scheduled_start": "2025-01-01T00:00:00Z",
                "file": f"val/events_{series_id}_grid.jsonl.zst",
                "ability_supplement": f"val-ability-supplements/{series_id}.jsonl.zst",
            }
        )
        game_rows.append(
            {
                "title": "val",
                "series_id": series_id,
                "session": "1",
                "game_id": game_id,
                "game_number": str(index),
                "session_valid": "true",
                "map": "Ascent",
                "team1_id": "team-a",
                "team1_name": "Team A",
                "team1_side": "attacker",
                "team1_score": "1",
                "team2_id": "team-b",
                "team2_name": "Team B",
                "team2_side": "defender",
                "team2_score": "0",
                "winner_team_id": "team-a",
                "started_at": "2025-01-01T00:00:00Z",
                "patch": "10.00",
            }
        )

    _write_csv(root / "val" / "series.csv", series_rows[0].keys(), series_rows)
    _write_csv(root / "meta" / "games.csv", game_rows[0].keys(), game_rows)
    output_dir = tmp_path / "processed"

    row_counts, _ = _write_full_ingest(root, output_dir, workers=2)

    assert row_counts["series"] == 6
    assert row_counts["games"] == 6
    assert row_counts["rounds"] == 6
    assert row_counts["kills"] == 6
    assert row_counts["plant_snapshots"] == 50
    assert all((output_dir / f"{name}.parquet").is_file() for name in TABLE_NAMES)
    series = pl.read_parquet(output_dir / "series.parquet")
    rounds = pl.read_parquet(output_dir / "rounds.parquet")
    labels = {row["series_id"]: row["plant_site"] for row in rounds.to_dicts()}
    rounds_by_series = {row["series_id"]: row for row in rounds.to_dicts()}
    assert rounds["planted"].to_list() == [True] * 6
    assert rounds_by_series["s6"]["planted_before_outcome"] is False
    assert all(
        rounds_by_series[series_id]["planted_before_outcome"] is True
        for series_id in ("s1", "s2", "s3", "s4", "s5")
    )
    assert rounds_by_series["s6"]["plant_site"] is None
    assert rounds_by_series["s6"]["plant_site_in_region"] is None
    assert rounds_by_series["s1"]["plant_position_source"] == "defuser_start"
    assert rounds_by_series["s2"]["plant_position_source"] == "alive_attacker_centroid"
    assert rounds_by_series["s3"]["plant_position_source"] == "alive_attacker_centroid"
    assert rounds_by_series["s1"]["plant_position_confidence"] == 0.75
    assert rounds_by_series["s2"]["plant_position_confidence"] > 0.99
    assert rounds_by_series["s3"]["plant_position_confidence"] > 0.99
    assert rounds_by_series["s4"]["plant_position_source"] == "alive_attacker_centroid"
    assert rounds_by_series["s4"]["plant_site"] is None
    assert rounds_by_series["s4"]["plant_site_source"] == "centroid_rejected"
    assert rounds_by_series["s4"]["plant_site_in_region"] is False
    assert rounds_by_series["s5"]["plant_site"] == "A"
    assert rounds_by_series["s5"]["plant_site_source"] == "nearest_outside_region"
    assert rounds_by_series["s5"]["plant_site_confidence"] == 0.0
    assert rounds_by_series["s5"]["plant_site_in_region"] is False
    snapshots = pl.read_parquet(output_dir / "plant_snapshots.parquet")
    assert snapshots.filter(pl.col("player_id") == "s1-p0-1")["alive"].to_list() == [False]
    assert snapshots.filter(pl.col("alive"))["alive"].len() == 45
    assert snapshots.filter(pl.col("series_id") == "s6").is_empty()
    round_start_players = pl.read_parquet(output_dir / "round_start_players.parquet")
    assert round_start_players.filter(pl.col("is_active")).height == 60
    assert round_start_players.filter(~pl.col("is_active")).height == 6
    player_events = pl.read_parquet(output_dir / "player_events.parquet").filter(
        pl.col("series_id") == "s1"
    )
    assert player_events["transition"].to_list() == ["death", "revive"]
    assert player_events["player_id"].to_list() == ["s1-p0-1", "s1-p0-1"]
    assert player_events["alive_after"].to_list() == [False, True]
    assert player_events["sequence_number"].to_list() == [4, 7]
    assert player_events["t_s_source"].to_list() == ["occurred_at", "occurred_at"]
    assert rounds_by_series["s6"]["plant_time_s"] == 23.0
    assert rounds["plant_time_source"].to_list() == ["occurred_at"] * 6
    assert rounds["round_end_s"].to_list() == [18.0] * 6
    assert rounds["round_end_time_source"].to_list() == ["occurred_at"] * 6
    assert rounds["plant_sequence_number"].to_list() == [5] * 6
    assert rounds_by_series["s1"]["round_end_sequence_number"] == 8
    assert all(
        rounds_by_series[series_id]["round_end_sequence_number"] == 7
        for series_id in ("s2", "s3", "s4", "s5", "s6")
    )
    assert snapshots.filter(pl.col("player_id") == "s1-bench").is_empty()
    assert labels["s1"] == labels["s2"] == "B"
    assert labels["s3"] == labels["s5"] == "A"
    assert all(
        row["plant_site_source"] == "inferred"
        for series_id, row in rounds_by_series.items()
        if series_id in {"s1", "s2", "s3"}
    )
    assert all(
        rounds_by_series[series_id]["plant_site_in_region"] is True
        for series_id in ("s1", "s2", "s3")
    )
    assert "planter_event: 0" in capsys.readouterr().out