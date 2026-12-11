"""Join ability-cast supplements to GRID event context."""

import json
from pathlib import Path
from typing import Any

import polars as pl
import zstandard


CASTS_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "t_s": pl.Float64,
    "occurred_at": pl.String,
    "grid_event_id": pl.String,
    "in_grid": pl.Boolean,
    "player_id": pl.String,
    "ability": pl.String,
    "slot": pl.String,
    "x": pl.Float64,
    "y": pl.Float64,
    "z": pl.Float64,
    "aim_x": pl.Float64,
    "aim_y": pl.Float64,
    "aim_z": pl.Float64,
    "quality": pl.String,
}


def _vector(value: Any) -> tuple[float | None, float | None, float | None]:
    if not isinstance(value, dict):
        return None, None, None
    result = []
    for axis in ("x", "y", "z"):
        try:
            coordinate = float(value[axis])
        except (KeyError, TypeError, ValueError):
            coordinate = None
        result.append(coordinate)
    return tuple(result)


def _spatial_state(cast: dict[str, Any]) -> tuple[Any, Any]:
    if cast.get("quality") == "gap_exceeded":
        frames = [
            frame
            for frame in (cast.get("frame_before"), cast.get("frame_after"))
            if isinstance(frame, dict) and isinstance(frame.get("position"), dict)
        ]
        if frames:
            nearest = min(frames, key=lambda frame: abs(float(frame.get("offset_ms", 0))))
            return nearest.get("position"), nearest.get("view")
    interpolated = cast.get("interpolated") or {}
    if not isinstance(interpolated, dict):
        return None, None
    return interpolated.get("position"), interpolated.get("view")


def parse_casts(
    path: str | Path,
    series_id: str,
    event_context: dict[str, dict[str, Any]],
    game_session_by_id: dict[str, int],
    excluded_event_ids: set[str] | None = None,
) -> pl.DataFrame:
    """Stream supplement rows and attach the matching GRID round and time."""
    path = Path(path)
    if not path.is_file():
        return pl.DataFrame(schema=CASTS_SCHEMA)

    excluded_event_ids = excluded_event_ids or set()
    rows = []
    with zstandard.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            cast = json.loads(line)
            event_id = cast.get("grid_event_id")
            if event_id is not None and str(event_id) in excluded_event_ids:
                continue
            context = event_context.get(str(event_id)) if event_id is not None else None
            game_id = str(cast.get("game_id")) if cast.get("game_id") is not None else None
            if context:
                game_id = context.get("game_id") or game_id
            position, aim = _spatial_state(cast)
            x, y, z = _vector(position)
            aim_x, aim_y, aim_z = _vector(aim)
            rows.append(
                {
                    "game_id": game_id,
                    "series_id": str(cast.get("series_id") or series_id),
                    "session": context.get("session") if context else game_session_by_id.get(game_id or "", 1),
                    "round_number": context.get("round_number") if context else None,
                    "t_s": context.get("t_s") if context else None,
                    "occurred_at": cast.get("occurred_at"),
                    "grid_event_id": str(event_id) if event_id is not None else None,
                    "in_grid": cast.get("in_grid") is True,
                    "player_id": str(cast.get("player_id")) if cast.get("player_id") is not None else None,
                    "ability": cast.get("ability"),
                    "slot": cast.get("slot"),
                    "x": x,
                    "y": y,
                    "z": z,
                    "aim_x": aim_x,
                    "aim_y": aim_y,
                    "aim_z": aim_z,
                    "quality": cast.get("quality"),
                }
            )
    if not rows:
        return pl.DataFrame(schema=CASTS_SCHEMA)
    return pl.DataFrame(rows, schema=CASTS_SCHEMA, strict=False)