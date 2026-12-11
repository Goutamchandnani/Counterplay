import json

import zstandard

from counterplay.ingest.casts import parse_casts


def _write_supplement(path, rows):
    with zstandard.open(path, "wt", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row) + "\n")


def test_parse_casts_joins_grid_context_and_uses_nearest_gap_frame(tmp_path):
    supplement_path = tmp_path / "casts.jsonl.zst"
    _write_supplement(
        supplement_path,
        [
            {
                "grid_event_id": "grid-cast-1",
                "series_id": "s1",
                "game_id": "g1",
                "player_id": "p1",
                "ability": "flash",
                "slot": "ability1",
                "occurred_at": "2025-01-01T00:00:10Z",
                "in_grid": True,
                "quality": "interpolated",
                "interpolated": {
                    "position": {"x": 1, "y": 2, "z": 3},
                    "view": {"x": 0, "y": 1, "z": 0},
                },
            },
            {
                "grid_event_id": "grid-cast-2",
                "series_id": "s1",
                "game_id": "g1",
                "player_id": "p2",
                "ability": "smoke",
                "slot": "ability2",
                "occurred_at": "2025-01-01T00:00:20Z",
                "in_grid": True,
                "quality": "gap_exceeded",
                "frame_before": {
                    "offset_ms": -100,
                    "position": {"x": 4, "y": 5, "z": 6},
                    "view": {"x": 0, "y": 0, "z": 1},
                },
                "frame_after": {
                    "offset_ms": 600,
                    "position": {"x": 7, "y": 8, "z": 9},
                    "view": {"x": 1, "y": 0, "z": 0},
                },
            },
            {
                "grid_event_id": "cancelled-cast",
                "series_id": "s1",
                "game_id": "g1",
                "in_grid": True,
                "quality": "missing_both",
            },
        ],
    )
    event_context = {
        "grid-cast-1": {
            "game_id": "g1",
            "series_id": "s1",
            "session": 2,
            "round_number": 4,
            "t_s": 12.5,
        },
        "grid-cast-2": {
            "game_id": "g1",
            "series_id": "s1",
            "session": 2,
            "round_number": 4,
            "t_s": 22.5,
        },
    }

    frame = parse_casts(
        supplement_path,
        "s1",
        event_context,
        {"g1": 1},
        excluded_event_ids={"cancelled-cast"},
    )
    first, second = frame.to_dicts()

    assert (first["session"], first["round_number"], first["t_s"]) == (2, 4, 12.5)
    assert (first["x"], first["y"], first["z"]) == (1.0, 2.0, 3.0)
    assert (first["aim_x"], first["aim_y"], first["aim_z"]) == (0.0, 1.0, 0.0)
    assert (second["x"], second["y"], second["z"]) == (4.0, 5.0, 6.0)
    assert (second["aim_x"], second["aim_y"], second["aim_z"]) == (0.0, 0.0, 1.0)