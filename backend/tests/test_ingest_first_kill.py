from counterplay.ingest.parse import _normalize_first_kills


def test_normalize_first_kills_uses_earliest_event_and_preserves_grid_flags():
    kills = [
        {
            "game_id": "game-a",
            "session": 1,
            "round_number": 1,
            "occurred_at": "2025-01-01T00:00:02Z",
            "grid_first_kill": True,
        },
        {
            "game_id": "game-a",
            "session": 1,
            "round_number": 1,
            "occurred_at": "2025-01-01T00:00:01Z",
            "grid_first_kill": False,
        },
        {
            "game_id": "game-a",
            "session": 1,
            "round_number": 1,
            "occurred_at": "2025-01-01T00:00:01Z",
            "grid_first_kill": True,
        },
        {
            "game_id": "game-a",
            "session": 1,
            "round_number": 2,
            "occurred_at": "",
            "grid_first_kill": False,
        },
        {
            "game_id": "game-a",
            "session": 1,
            "round_number": 2,
            "occurred_at": "",
            "grid_first_kill": True,
        },
        {
            "game_id": "game-a",
            "session": 1,
            "round_number": None,
            "occurred_at": "2025-01-01T00:00:00Z",
            "grid_first_kill": True,
        },
    ]

    normalized = _normalize_first_kills(kills)

    assert [row["first_kill"] for row in normalized] == [False, True, False, True, False, False]
    assert [row["grid_first_kill"] for row in normalized] == [
        row["grid_first_kill"] for row in kills
    ]
    assert all("first_kill" not in row for row in kills)