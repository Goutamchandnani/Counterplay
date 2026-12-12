"""Parse one GRID VALORANT series into normalized table rows."""

import csv
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from functools import lru_cache
import math
from pathlib import Path
import re
from typing import Any

import numpy as np
import polars as pl
from sklearn.cluster import DBSCAN

from counterplay.config import data_dir
from counterplay.ingest.casts import parse_casts
from counterplay.ingest.reader import iter_envelopes
from counterplay.maps import (
    assign_centroid_site,
    assign_named_site,
    inside_named_site_region,
)


SITE_CLUSTER_EPSILON = 1500.0
ALIVE_ATTACKER_COHESION_RADIUS = 2000.0
SITE_AMBIGUITY_RATIO = 1.1

SERIES_SCHEMA = {
    "series_id": pl.String,
    "date": pl.String,
    "tournament": pl.String,
    "stage": pl.String,
    "team_a": pl.String,
    "team_a_name": pl.String,
    "team_b": pl.String,
    "team_b_name": pl.String,
}
GAMES_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "game_number": pl.Int64,
    "valid": pl.Boolean,
    "session_valid": pl.Boolean,
    "map": pl.String,
    "team_a": pl.String,
    "team_a_name": pl.String,
    "team_a_side": pl.String,
    "score_a": pl.Int64,
    "team_b": pl.String,
    "team_b_name": pl.String,
    "team_b_side": pl.String,
    "score_b": pl.Int64,
    "winner": pl.String,
    "started_at": pl.String,
    "patch": pl.String,
    "unscored_rounds_dropped": pl.Int64,
}
ROUNDS_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "source_round_number": pl.Int64,
    "attacking_team": pl.String,
    "winner": pl.String,
    "win_condition": pl.String,
    "planted": pl.Boolean,
    "planted_before_outcome": pl.Boolean,
    "plant_x": pl.Float64,
    "plant_y": pl.Float64,
    "plant_position_source": pl.String,
    "plant_position_confidence": pl.Float64,
    "plant_site": pl.String,
    "plant_site_source": pl.String,
    "plant_site_confidence": pl.Float64,
    "plant_site_in_region": pl.Boolean,
    "plant_time_s": pl.Float64,
    "plant_time_source": pl.String,
    "defused": pl.Boolean,
    "started_at": pl.String,
    "ended": pl.Boolean,
    "round_end_s": pl.Float64,
    "round_end_time_source": pl.String,
    "round_end_sequence_number": pl.Int64,
    "round_end_event_index": pl.Int64,
    "plant_sequence_number": pl.Int64,
    "plant_event_index": pl.Int64,
}
KILLS_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "t_s": pl.Float64,
    "occurred_at": pl.String,
    "grid_event_id": pl.String,
    "killer_id": pl.String,
    "killer_team_id": pl.String,
    "victim_id": pl.String,
    "victim_team_id": pl.String,
    "killer_x": pl.Float64,
    "killer_y": pl.Float64,
    "victim_x": pl.Float64,
    "victim_y": pl.Float64,
    "weapon": pl.String,
    "grid_first_kill": pl.Boolean,
    "first_kill": pl.Boolean,
}
PLANT_SNAPSHOTS_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "player_id": pl.String,
    "team_id": pl.String,
    "side": pl.String,
    "x": pl.Float64,
    "y": pl.Float64,
    "alive": pl.Boolean,
}
ECONOMY_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "team_id": pl.String,
    "side": pl.String,
    "money": pl.Float64,
    "loadout_value": pl.Float64,
    "net_worth": pl.Float64,
    "occurred_at": pl.String,
}
ROUND_START_PLAYERS_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "player_id": pl.String,
    "team_id": pl.String,
    "side": pl.String,
    "is_active": pl.Boolean,
    "alive": pl.Boolean,
}
PLAYER_EVENTS_SCHEMA = {
    "game_id": pl.String,
    "series_id": pl.String,
    "session": pl.Int64,
    "round_number": pl.Int64,
    "t_s": pl.Float64,
    "t_s_source": pl.String,
    "sequence_number": pl.Int64,
    "event_index": pl.Int64,
    "event_type": pl.String,
    "transition": pl.String,
    "player_id": pl.String,
    "team_id": pl.String,
    "alive_after": pl.Boolean,
}


@dataclass(frozen=True)
class SiteCluster:
    site_id: str
    x: float
    y: float


@lru_cache(maxsize=8)
def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def _integer(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _number(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _boolean(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


def _position(value: Any) -> tuple[float, float] | None:
    if not isinstance(value, dict):
        return None
    x = _number(value.get("x"))
    y = _number(value.get("y"))
    if x is None or y is None:
        return None
    return x, y


def _centroid(positions: list[tuple[float, float]]) -> tuple[float, float] | None:
    if not positions:
        return None
    return (
        sum(position[0] for position in positions) / len(positions),
        sum(position[1] for position in positions) / len(positions),
    )


def _event_timestamp(value: str | None) -> float | None:
    if not value:
        return None
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.timestamp()


def _nearest_planter_snapshot(
    actor: dict[str, Any],
    plant_timestamp: float | None,
    snapshots: list[tuple[float | None, str, tuple[float, float]]],
) -> tuple[float, float] | None:
    """Find the planter's closest logged player state within five seconds."""
    if actor.get("type") == "team" or plant_timestamp is None or actor.get("id") is None:
        return None
    planter_id = str(actor["id"])
    candidates = [
        (abs(timestamp - plant_timestamp), index, position)
        for index, (timestamp, player_id, position) in enumerate(snapshots)
        if timestamp is not None
        and player_id == planter_id
        and abs(timestamp - plant_timestamp) <= 5.0
    ]
    return min(candidates, default=None, key=lambda candidate: (candidate[0], candidate[1]))[2] if candidates else None


def _spike_position(value: Any, in_objective: bool = False) -> tuple[float, float] | None:
    """Read an explicit spike/objective coordinate when the feed provides one."""
    if isinstance(value, dict):
        if in_objective:
            position = _position(value)
            if position is not None:
                return position
        for key, child in value.items():
            objective_context = in_objective or any(
                token in str(key).casefold() for token in ("spike", "bomb", "objective")
            )
            if objective_context:
                position = _position(child)
                if position is not None:
                    return position
            nested = _spike_position(child, objective_context)
            if nested is not None:
                return nested
    elif isinstance(value, list):
        for child in value:
            nested = _spike_position(child, in_objective)
            if nested is not None:
                return nested
    return None


def _state_player_positions(
    game_state: dict[str, Any] | None,
) -> list[tuple[str, tuple[float, float]]]:
    positions = []
    if not isinstance(game_state, dict):
        return positions
    for team in game_state.get("teams") or []:
        if not isinstance(team, dict):
            continue
        for player in team.get("players") or []:
            if not isinstance(player, dict) or player.get("participationStatus") == "inactive":
                continue
            player_id = player.get("id")
            position = _position(player.get("position"))
            if player_id is not None and position is not None:
                positions.append((str(player_id), position))
    return positions


def infer_plant_position(
    actor: dict[str, Any],
    game_state: dict[str, Any] | None,
    *,
    snapshot_planter_position: tuple[float, float] | None = None,
    defuser_position: tuple[float, float] | None = None,
    defuser_source: str = "defuser_event",
    spike_position: tuple[float, float] | None = None,
) -> tuple[tuple[float, float] | None, str | None, float | None]:
    """Return the first available plant-position estimate and evidence score."""
    actor_state = actor.get("state") or {}
    actor_game = actor_state.get("game") or {}
    event_position = _position(actor_game.get("position"))
    if event_position is not None:
        return event_position, "planter_event", 1.0
    if snapshot_planter_position is not None:
        return snapshot_planter_position, "snapshot_planter", 0.95
    if defuser_position is not None:
        confidence = 0.75 if defuser_source == "defuser_start" else 0.65
        return defuser_position, defuser_source, confidence
    if spike_position is not None:
        return spike_position, "spike_event", 0.9
    if not isinstance(game_state, dict):
        return None, None, None

    alive_attacker_positions = []
    alive_attacker_position_missing = False
    for team in game_state.get("teams") or []:
        if not isinstance(team, dict):
            continue
        is_attacker = str(team.get("side", "")).lower() == "attacker"
        for player in team.get("players") or []:
            if not isinstance(player, dict):
                continue
            if player.get("participationStatus") == "inactive":
                continue
            player_position = _position(player.get("position"))
            if is_attacker and player.get("alive") is True:
                if player_position is None:
                    alive_attacker_position_missing = True
                else:
                    alive_attacker_positions.append(player_position)

    if alive_attacker_position_missing:
        return None, None, None
    alive_centroid = _centroid(alive_attacker_positions)
    if alive_centroid is None:
        return None, None, None
    max_distance = max(math.dist(position, alive_centroid) for position in alive_attacker_positions)
    if max_distance <= ALIVE_ATTACKER_COHESION_RADIUS:
        confidence = 1.0 - max_distance / ALIVE_ATTACKER_COHESION_RADIUS
        return alive_centroid, "alive_attacker_centroid", confidence
    return None, None, None


def _merge_plant_snapshot_state(
    partial_state: dict[str, Any] | None,
    round_start_state: dict[str, Any] | None,
    attacking_team: str | None,
    dead_player_ids: set[str],
) -> dict[str, Any] | None:
    if not isinstance(partial_state, dict):
        return None

    start_teams = {
        str(team.get("id")): team
        for team in (round_start_state or {}).get("teams", [])
        if isinstance(team, dict) and team.get("id") is not None
    }
    partial_teams = [team for team in partial_state.get("teams", []) if isinstance(team, dict)]
    merged_teams = []
    for team in partial_teams:
        merged_team = team.copy()
        team_id = str(team.get("id")) if team.get("id") is not None else None
        start_team = start_teams.get(team_id or "", {})
        if not merged_team.get("side"):
            side = start_team.get("side")
            if not side and attacking_team and team_id:
                side = "attacker" if team_id == attacking_team else "defender"
            if side:
                merged_team["side"] = side

        start_players = {
            str(player.get("id")): player
            for player in start_team.get("players", [])
            if isinstance(player, dict) and player.get("id") is not None
        }
        merged_players = []
        for player in team.get("players", []):
            if not isinstance(player, dict):
                continue
            merged_player = player.copy()
            player_id = str(player.get("id")) if player.get("id") is not None else None
            start_player = start_players.get(player_id or "", {})
            if merged_player.get("participationStatus") is None:
                participation_status = start_player.get("participationStatus")
                if participation_status is not None:
                    merged_player["participationStatus"] = participation_status
            if player_id and not isinstance(merged_player.get("alive"), bool):
                if player_id in dead_player_ids:
                    merged_player["alive"] = False
                else:
                    initial_alive = start_player.get("alive")
                    if isinstance(initial_alive, bool):
                        merged_player["alive"] = initial_alive
            merged_players.append(merged_player)
        merged_team["players"] = merged_players
        merged_teams.append(merged_team)

    merged_state = partial_state.copy()
    merged_state["teams"] = merged_teams
    return merged_state


def fit_site_clusters(
    positions_by_map: dict[str, list[tuple[float, float]]],
    epsilon: float = SITE_CLUSTER_EPSILON,
) -> dict[str, list[SiteCluster]]:
    """Build deterministic provisional per-map clusters from plant proxies."""
    clusters_by_map = {}
    for map_name, positions in positions_by_map.items():
        if not positions:
            continue
        coordinates = np.asarray(positions, dtype=float)
        labels = DBSCAN(eps=epsilon, min_samples=1).fit_predict(coordinates)
        centers = []
        for label in set(labels):
            members = coordinates[labels == label]
            centers.append((float(members[:, 0].mean()), float(members[:, 1].mean())))
        centers.sort()
        clusters_by_map[map_name] = [
            SiteCluster(site_id=f"cluster_{index}", x=x, y=y)
            for index, (x, y) in enumerate(centers, start=1)
        ]
    return clusters_by_map


def assign_plant_site(
    position: tuple[float, float] | None, clusters: list[SiteCluster]
) -> tuple[str | None, float | None]:
    """Assign a proxy to its nearest unambiguous cluster and return confidence."""
    if position is None or not clusters:
        return None, None
    distances = sorted(
        (math.dist(position, (cluster.x, cluster.y)), cluster.site_id)
        for cluster in clusters
    )
    nearest_distance, nearest_site = distances[0]
    if len(distances) == 1:
        return nearest_site, 1.0
    second_distance = distances[1][0]
    confidence = (
        (second_distance - nearest_distance) / second_distance
        if second_distance > 0
        else 0.0
    )
    if second_distance <= SITE_AMBIGUITY_RATIO * nearest_distance:
        return None, confidence
    return nearest_site, confidence


def _frame(rows: list[dict[str, Any]], schema: dict[str, pl.DataType]) -> pl.DataFrame:
    if not rows:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame(rows, schema=schema, strict=False)


def _round_number(round_id: Any) -> int | None:
    if not isinstance(round_id, str):
        return None
    match = re.fullmatch(r"round-(\d+)", round_id)
    return int(match.group(1)) if match else None


def _game_from_state(event: dict[str, Any], game_id: str | None) -> dict[str, Any] | None:
    if game_id is None:
        return None
    state = event.get("seriesState") or {}
    for game in state.get("games") or []:
        if isinstance(game, dict) and str(game.get("id")) == game_id:
            return game
    return None


def _event_clock(event: dict[str, Any], game_id: str | None) -> dict[str, Any] | None:
    actor = event.get("actor") or {}
    target = event.get("target") or {}
    target_state = target.get("state") or {}
    if target.get("type") == "gameClock" and target_state:
        return target_state
    actor_state = actor.get("state") or {}
    if actor.get("type") == "game" and isinstance(actor_state.get("clock"), dict):
        return actor_state["clock"]
    game = _game_from_state(event, game_id)
    if game and isinstance(game.get("clock"), dict):
        return game["clock"]
    return None


def _elapsed_seconds(
    clock: dict[str, Any] | None, origin: tuple[float, bool] | None
) -> float | None:
    if clock is None or origin is None:
        return None
    current = _number(clock.get("currentSeconds"))
    if current is None:
        return None
    start, ticks_backwards = origin
    if bool(clock.get("ticksBackwards")) != ticks_backwards:
        return None
    elapsed = start - current if ticks_backwards else current - start
    return max(0.0, elapsed)


def _elapsed_seconds_from_timestamps(
    event_timestamp: float | None, origin_timestamp: float | None
) -> float | None:
    if event_timestamp is None or origin_timestamp is None:
        return None
    elapsed = event_timestamp - origin_timestamp
    return elapsed if elapsed >= 0 else None


def _elapsed_seconds_with_source(
    event_timestamp: float | None,
    timestamp_origin: float | None,
    clock: dict[str, Any] | None,
    clock_origin: tuple[float, bool] | None,
) -> tuple[float | None, str]:
    if timestamp_origin is not None:
        elapsed = _elapsed_seconds_from_timestamps(event_timestamp, timestamp_origin)
        return elapsed, "occurred_at" if elapsed is not None else "unavailable"
    elapsed = _elapsed_seconds(clock, clock_origin)
    return elapsed, "game_clock" if elapsed is not None else "unavailable"


def _game_row(row: dict[str, str], series_id: str) -> dict[str, Any]:
    session_valid = _boolean(row.get("session_valid"))
    return {
        "game_id": row.get("game_id"),
        "series_id": series_id,
        "session": _integer(row.get("session")) or 1,
        "game_number": _integer(row.get("game_number")),
        "valid": session_valid,
        "session_valid": session_valid,
        "map": (row.get("map") or "").lower() or None,
        "team_a": row.get("team1_id"),
        "team_a_name": row.get("team1_name"),
        "team_a_side": row.get("team1_side"),
        "score_a": _integer(row.get("team1_score")),
        "team_b": row.get("team2_id"),
        "team_b_name": row.get("team2_name"),
        "team_b_side": row.get("team2_side"),
        "score_b": _integer(row.get("team2_score")),
        "winner": row.get("winner_team_id") or None,
        "started_at": row.get("started_at") or None,
        "patch": row.get("patch") or None,
    }


def _series_row(
    row: dict[str, str], game_rows: list[dict[str, str]], series_id: str
) -> dict[str, Any]:
    first_game = min(
        game_rows,
        key=lambda game: (_integer(game.get("session")) or 1, _integer(game.get("game_number")) or 0),
        default=None,
    )
    team_names = (row.get("teams") or "").split(" vs ", maxsplit=1)
    team_a_name = first_game.get("team1_name") if first_game else (team_names[0] if team_names else None)
    team_b_name = first_game.get("team2_name") if first_game else (team_names[1] if len(team_names) > 1 else None)
    scheduled_start = row.get("scheduled_start") or ""
    try:
        series_date = date.fromisoformat(scheduled_start[:10]).isoformat()
    except ValueError:
        series_date = None
    return {
        "series_id": series_id,
        "date": series_date,
        "tournament": row.get("event"),
        "stage": row.get("stage"),
        "team_a": first_game.get("team1_id") if first_game else None,
        "team_a_name": team_a_name,
        "team_b": first_game.get("team2_id") if first_game else None,
        "team_b_name": team_b_name,
    }


def _new_round(
    series_id: str,
    session: int,
    game_id: str,
    round_number: int,
    game_meta: dict[tuple[int, str], dict[str, str]],
    started_at: str | None = None,
) -> dict[str, Any]:
    game = game_meta.get((session, game_id), {})
    return {
        "game_id": game_id,
        "series_id": series_id,
        "session": session,
        "round_number": round_number,
        "source_round_number": round_number,
        "attacking_team": None,
        "winner": None,
        "win_condition": None,
        "planted": False,
        "planted_before_outcome": False,
        "plant_x": None,
        "plant_y": None,
        "plant_position_source": None,
        "plant_position_confidence": None,
        "plant_site": None,
        "plant_site_source": None,
        "plant_site_confidence": None,
        "plant_site_in_region": None,
        "plant_time_s": None,
        "plant_time_source": None,
        "defused": False,
        "started_at": started_at,
        "ended": False,
        "round_end_s": None,
        "round_end_time_source": None,
        "round_end_sequence_number": None,
        "round_end_event_index": None,
        "plant_sequence_number": None,
        "plant_event_index": None,
        "_map": (game.get("map") or "").lower(),
        "_plant_position": None,
    }


def _round_start_player_rows(
    game_state: dict[str, Any],
    series_id: str,
    session: int,
    game_id: str,
    round_number: int,
) -> list[dict[str, Any]]:
    rows = []
    for team in game_state.get("teams") or []:
        if not isinstance(team, dict):
            continue
        team_id = str(team["id"]) if team.get("id") is not None else None
        side = str(team.get("side") or "").casefold() or None
        for player in team.get("players") or []:
            if not isinstance(player, dict):
                continue
            rows.append(
                {
                    "game_id": game_id,
                    "series_id": series_id,
                    "session": session,
                    "round_number": round_number,
                    "player_id": str(player["id"]) if player.get("id") is not None else None,
                    "team_id": team_id,
                    "side": side,
                    "is_active": player.get("participationStatus") != "inactive",
                    "alive": player.get("alive") if isinstance(player.get("alive"), bool) else None,
                }
            )
    return rows


def _player_transition_row(
    event: dict[str, Any],
    transition: str,
    series_id: str,
    session: int,
    game_id: str,
    round_number: int,
    t_s: float | None,
    t_s_source: str,
    sequence_number: int | None,
    event_index: int,
) -> dict[str, Any]:
    target = event.get("target") or {}
    actor = event.get("actor") or {}
    participant = target if transition == "death" or target.get("type") == "player" else actor
    state = participant.get("state") or {}
    game_state = state.get("game") or {}
    alive_after = game_state.get("alive")
    if transition == "death":
        alive_after = False
    elif alive_after is True:
        transition = "revive"
    else:
        transition = "revive_unconfirmed"
    return {
        "game_id": game_id,
        "series_id": series_id,
        "session": session,
        "round_number": round_number,
        "t_s": t_s,
        "t_s_source": t_s_source,
        "sequence_number": sequence_number,
        "event_index": event_index,
        "event_type": str(event.get("type") or ""),
        "transition": transition,
        "player_id": str(participant["id"]) if participant.get("id") is not None else None,
        "team_id": (
            str(state["teamId"])
            if state.get("teamId") is not None
            else str(game_state["teamId"])
            if game_state.get("teamId") is not None
            else None
        ),
        "alive_after": alive_after if isinstance(alive_after, bool) else None,
    }


def _normalize_completed_rounds(
    rounds_by_key: dict[tuple[int, str, int], dict[str, Any]],
    game_meta: dict[tuple[int, str], dict[str, str]],
) -> tuple[dict[tuple[int, str, int], dict[str, Any]], dict[tuple[int, str, int], int]]:
    rounds_by_game = defaultdict(list)
    for key, row in rounds_by_key.items():
        rounds_by_game[key[:2]].append((key, row))

    normalized_rounds = {}
    round_number_map = {}
    for game_key, game_rounds in rounds_by_game.items():
        metadata = game_meta.get(game_key, {})
        is_valid = _boolean(metadata.get("session_valid"))
        if is_valid:
            team_ids = {metadata.get("team1_id"), metadata.get("team2_id")}
            completed = [
                (key, row)
                for key, row in game_rounds
                if row.get("winner") is not None and row["winner"] in team_ids
            ]
            completed.sort(key=lambda item: item[0][2])
            for new_number, (source_key, source_row) in enumerate(completed, start=1):
                row = source_row.copy()
                row["round_number"] = new_number
                row["source_round_number"] = source_key[2]
                normalized_key = (source_key[0], source_key[1], new_number)
                normalized_rounds[normalized_key] = row
                round_number_map[source_key] = new_number
        else:
            for source_key, source_row in game_rounds:
                source_row["source_round_number"] = source_key[2]
                normalized_rounds[source_key] = source_row
                round_number_map[source_key] = source_key[2]
    return normalized_rounds, round_number_map


def _remap_event_rows(
    rows: list[dict[str, Any]], round_number_map: dict[tuple[int, str, int], int]
) -> list[dict[str, Any]]:
    remapped = []
    for source_row in rows:
        row = source_row.copy()
        round_number = row.get("round_number")
        if round_number is None:
            remapped.append(row)
            continue
        key = (row["session"], row["game_id"], round_number)
        mapped_number = round_number_map.get(key)
        if mapped_number is None:
            continue
        row["round_number"] = mapped_number
        remapped.append(row)
    return remapped


def _team_economy_rows(
    game_state: dict[str, Any] | None,
    series_id: str,
    session: int,
    game_id: str,
    round_number: int,
    occurred_at: str,
) -> list[dict[str, Any]]:
    rows = []
    if not game_state:
        return rows
    for team in game_state.get("teams") or []:
        if not isinstance(team, dict):
            continue
        rows.append(
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": session,
                "round_number": round_number,
                "team_id": str(team.get("id")) if team.get("id") is not None else None,
                "side": team.get("side"),
                "money": _number(team.get("money")),
                "loadout_value": _number(team.get("loadoutValue")),
                "net_worth": _number(team.get("netWorth")),
                "occurred_at": occurred_at,
            }
        )
    return rows


def _kill_weapon(actor: dict[str, Any]) -> str | None:
    state_delta = actor.get("stateDelta") or {}
    game_delta = state_delta.get("game") or {}
    weapons = game_delta.get("weaponKills")
    if isinstance(weapons, dict) and len(weapons) == 1:
        return str(next(iter(weapons)))
    return None


def _kill_row(
    event: dict[str, Any],
    occurred_at: str,
    series_id: str,
    session: int,
    game_id: str,
    round_number: int | None,
    t_s: float | None,
) -> dict[str, Any]:
    actor = event.get("actor") or {}
    target = event.get("target") or {}
    actor_state = actor.get("state") or {}
    target_state = target.get("state") or {}
    killer_position = _position((actor_state.get("game") or {}).get("position"))
    victim_position = _position((target_state.get("game") or {}).get("position"))
    return {
        "game_id": game_id,
        "series_id": series_id,
        "session": session,
        "round_number": round_number,
        "t_s": t_s,
        "occurred_at": occurred_at,
        "grid_event_id": event.get("id"),
        "killer_id": str(actor.get("id")) if actor.get("id") is not None else None,
        "killer_team_id": str(actor_state.get("teamId")) if actor_state.get("teamId") is not None else None,
        "victim_id": str(target.get("id")) if target.get("id") is not None else None,
        "victim_team_id": str(target_state.get("teamId")) if target_state.get("teamId") is not None else None,
        "killer_x": killer_position[0] if killer_position else None,
        "killer_y": killer_position[1] if killer_position else None,
        "victim_x": victim_position[0] if victim_position else None,
        "victim_y": victim_position[1] if victim_position else None,
        "weapon": _kill_weapon(actor),
        "grid_first_kill": (actor_state.get("round") or {}).get("firstKill") is True,
        "first_kill": False,
    }


def _normalize_first_kills(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized_rows = [row.copy() for row in rows]
    by_round = defaultdict(list)
    for index, row in enumerate(normalized_rows):
        row["first_kill"] = False
        if row.get("round_number") is None:
            continue
        key = (row["session"], row["game_id"], row["round_number"])
        by_round[key].append((index, row))

    for round_kills in by_round.values():
        first_index, _ = min(
            round_kills,
            key=lambda item: (
                not bool(item[1].get("occurred_at")),
                item[1].get("occurred_at") or "",
                item[0],
            ),
        )
        normalized_rows[first_index]["first_kill"] = True
    return normalized_rows


def parse_series(series_id: str | int, root: Path | None = None) -> dict[str, pl.DataFrame]:
    """Parse one series feed and its metadata/supplement into Polars frames."""
    series_id = str(series_id)
    root = Path(root) if root is not None else data_dir()
    series_rows = [
        row for row in _read_csv(root / "val" / "series.csv") if row.get("series_id") == series_id
    ]
    if not series_rows:
        raise ValueError(f"Series {series_id} is not listed in val/series.csv")
    series_row = series_rows[0]
    game_metadata_rows = [
        row
        for row in _read_csv(root / "meta" / "games.csv")
        if row.get("title") == "val" and row.get("series_id") == series_id
    ]
    game_meta = {
        (_integer(row.get("session")) or 1, str(row.get("game_id"))): row
        for row in game_metadata_rows
    }
    game_rows = [_game_row(row, series_id) for row in game_metadata_rows]

    rounds_by_key: dict[tuple[int, str, int], dict[str, Any]] = {}
    kills = []
    snapshots_by_round = {}
    plant_events_by_round = defaultdict(list)
    player_positions_by_round = defaultdict(list)
    defuser_positions_by_round = defaultdict(list)
    spike_positions_by_round = defaultdict(list)
    round_start_players_by_round = {}
    player_events = []
    economy_by_key = {}
    ability_event_context = {}
    current_game_by_session: dict[int, str] = {}
    current_round_by_game: dict[tuple[int, str], int] = {}
    round_start_state_by_key = {}
    dead_player_ids_by_round = defaultdict(set)
    clock_by_game = {}
    clock_origin_by_round = {}
    clock_origin_timestamp_by_round = {}
    clock_origin_pending = set()

    feed_path = root / series_row["file"]
    for envelope in iter_envelopes(feed_path):
        session = envelope.session_index
        payload = envelope.payload
        occurred_at = payload.get("occurredAt")
        event_timestamp = _event_timestamp(occurred_at)
        sequence_number = _integer(payload.get("sequenceNumber"))
        for event_index, event in enumerate(payload.get("events", [])):
            event_type = event.get("type")
            actor = event.get("actor") or {}
            target = event.get("target") or {}
            actor_id = str(actor.get("id")) if actor.get("id") is not None else None
            target_id = str(target.get("id")) if target.get("id") is not None else None

            if event_type == "series-started-game" and target_id:
                current_game_by_session[session] = target_id
            elif event_type == "series-!started-game" and target_id:
                if current_game_by_session.get(session) == target_id:
                    current_game_by_session.pop(session, None)

            if event_type == "game-started-round" and actor_id:
                current_game_by_session[session] = actor_id
            game_id = current_game_by_session.get(session)
            if event_type == "game-started-round" and actor_id:
                game_id = actor_id
            if event_type in {"game-set-gameClock", "game-ended-round"} and actor.get("type") == "game" and actor_id:
                game_id = actor_id
                current_game_by_session[session] = actor_id
            if game_id is None:
                continue

            round_key_for_clock = None
            round_number = current_round_by_game.get((session, game_id))
            if event_type == "game-started-round":
                round_number = _round_number(target_id) or round_number
                if round_number is not None:
                    current_round_by_game[(session, game_id)] = round_number
                    round_key_for_clock = (session, game_id, round_number)
                    clock_origin_by_round.pop(round_key_for_clock, None)
                    clock_origin_timestamp_by_round.pop(round_key_for_clock, None)
                    clock_origin_pending.discard(round_key_for_clock)
                    if (session, game_id) in game_meta:
                        round_key = (session, game_id, round_number)
                        round_record = rounds_by_key.setdefault(
                            round_key,
                            _new_round(series_id, session, game_id, round_number, game_meta, occurred_at),
                        )
                        round_record["started_at"] = occurred_at
                        game_state = actor.get("state") or {}
                        round_start_state_by_key[round_key] = game_state
                        round_start_players_by_round[round_key] = _round_start_player_rows(
                            game_state, series_id, session, game_id, round_number
                        )
                        teams = game_state.get("teams") or []
                        attacking_team = next(
                            (
                                str(team.get("id"))
                                for team in teams
                                if isinstance(team, dict) and str(team.get("side", "")).lower() == "attacker"
                            ),
                            None,
                        )
                        round_record["attacking_team"] = attacking_team
                        for economy_row in _team_economy_rows(
                            game_state, series_id, session, game_id, round_number, occurred_at or ""
                        ):
                            key = (session, game_id, round_number, economy_row["team_id"])
                            economy_by_key[key] = economy_row
            elif event_type == "round-started-freezetime":
                round_number = _round_number(actor_id) or round_number
                if round_number is not None:
                    current_round_by_game[(session, game_id)] = round_number
                    round_key_for_clock = (session, game_id, round_number)
                    clock_origin_by_round.pop(round_key_for_clock, None)
                    clock_origin_timestamp_by_round.pop(round_key_for_clock, None)
                    clock_origin_pending.discard(round_key_for_clock)
                    if (session, game_id) in game_meta:
                        rounds_by_key.setdefault(
                            (session, game_id, round_number),
                            _new_round(series_id, session, game_id, round_number, game_meta, occurred_at),
                        )
            else:
                round_key_for_clock = (
                    (session, game_id, round_number) if round_number is not None else None
                )

            clock = _event_clock(event, game_id)
            if clock:
                previous = clock_by_game.get((session, game_id), {}).copy()
                previous.update(clock)
                clock_by_game[(session, game_id)] = previous

            if event_type == "round-ended-freezetime" and round_key_for_clock:
                clock_origin_pending.add(round_key_for_clock)
            if event_type == "game-set-gameClock" and round_key_for_clock in clock_origin_pending:
                current_clock = clock_by_game.get((session, game_id), {})
                seconds = _number(current_clock.get("currentSeconds"))
                direction = current_clock.get("ticksBackwards")
                if seconds is not None and isinstance(direction, bool):
                    clock_origin_by_round[round_key_for_clock] = (seconds, direction)
                    clock_origin_timestamp_by_round[round_key_for_clock] = event_timestamp
                    clock_origin_pending.discard(round_key_for_clock)

            if round_number is None:
                continue
            round_key = (session, game_id, round_number)
            if (session, game_id) not in game_meta:
                continue
            round_record = rounds_by_key.setdefault(
                round_key,
                _new_round(series_id, session, game_id, round_number, game_meta, occurred_at),
            )
            current_clock = clock_by_game.get((session, game_id))
            timestamp_origin = clock_origin_timestamp_by_round.get(round_key)
            t_s, t_s_source = _elapsed_seconds_with_source(
                event_timestamp,
                timestamp_origin,
                current_clock,
                clock_origin_by_round.get(round_key),
            )
            event_game_state = _game_from_state(event, game_id)
            for player_id, position in _state_player_positions(event_game_state):
                player_positions_by_round[round_key].append(
                    (event_timestamp, player_id, position)
                )
            for participant in (actor, target):
                if participant.get("type") != "player" or participant.get("id") is None:
                    continue
                participant_state = participant.get("state") or {}
                participant_game = participant_state.get("game") or {}
                participant_position = _position(participant_game.get("position"))
                if participant_position is not None:
                    player_positions_by_round[round_key].append(
                        (event_timestamp, str(participant["id"]), participant_position)
                    )

            event_type_name = str(event_type or "").casefold()
            if "defuse" in event_type_name and actor.get("type") == "player":
                actor_state = actor.get("state") or {}
                actor_game = actor_state.get("game") or {}
                defuser_position = _position(actor_game.get("position"))
                if defuser_position is not None:
                    source = (
                        "defuser_start"
                        if "begin" in event_type_name or "start" in event_type_name
                        else "defuser_event"
                    )
                    defuser_positions_by_round[round_key].append(
                        (event_timestamp, source, defuser_position)
                    )
            if any(token in event_type_name for token in ("bomb", "spike", "defuse", "explode")):
                spike_position = _spike_position(event)
                if spike_position is not None:
                    spike_positions_by_round[round_key].append(
                        (event_timestamp, spike_position)
                    )

            if event_type == "team-won-round":
                winner_id = actor_id
                if winner_id is None and actor.get("state", {}).get("id") is not None:
                    winner_id = str(actor["state"]["id"])
                round_record["winner"] = winner_id
                round_record["win_condition"] = (actor.get("state") or {}).get("round", {}).get("winType")
                round_record["round_end_s"] = t_s
                round_record["round_end_time_source"] = t_s_source
                round_record["round_end_sequence_number"] = sequence_number
                round_record["round_end_event_index"] = event_index
            elif event_type == "player-killed-player":
                kill_row = _kill_row(
                    event, occurred_at or "", series_id, session, game_id, round_number, t_s
                )
                kills.append(kill_row)
                player_events.append(
                    _player_transition_row(
                        event,
                        "death",
                        series_id,
                        session,
                        game_id,
                        round_number,
                        t_s,
                        t_s_source,
                        sequence_number,
                        event_index,
                    )
                )
                if kill_row["victim_id"] is not None:
                    dead_player_ids_by_round[round_key].add(kill_row["victim_id"])
            elif "reviv" in event_type_name:
                player_events.append(
                    _player_transition_row(
                        event,
                        "revive",
                        series_id,
                        session,
                        game_id,
                        round_number,
                        t_s,
                        t_s_source,
                        sequence_number,
                        event_index,
                    )
                )
            elif event_type in {"player-completed-plantBomb", "team-completed-plantBomb"}:
                game_state = _merge_plant_snapshot_state(
                    event_game_state,
                    round_start_state_by_key.get(round_key),
                    round_record["attacking_team"],
                    dead_player_ids_by_round[round_key],
                )
                round_record["planted"] = True
                if round_record["plant_time_s"] is None:
                    round_record["plant_time_s"] = t_s
                    round_record["plant_time_source"] = t_s_source
                if round_record["plant_sequence_number"] is None:
                    round_record["plant_sequence_number"] = sequence_number
                    round_record["plant_event_index"] = event_index
                plant_key = (session, game_id, round_number)
                plant_events_by_round[round_key].append(
                    {
                        "actor": actor,
                        "game_state": game_state,
                        "timestamp": event_timestamp,
                    }
                )
                if game_state:
                    snapshot_rows = {}
                    for team in game_state.get("teams") or []:
                        if not isinstance(team, dict):
                            continue
                        for player_index, player in enumerate(team.get("players") or []):
                            if not isinstance(player, dict):
                                continue
                            if player.get("participationStatus") == "inactive":
                                continue
                            player_position = _position(player.get("position"))
                            player_id = str(player.get("id")) if player.get("id") is not None else None
                            team_id = str(team.get("id")) if team.get("id") is not None else None
                            snapshot_key = player_id or f"missing:{team_id}:{player_index}"
                            snapshot_rows[snapshot_key] = {
                                "game_id": game_id,
                                "series_id": series_id,
                                "session": session,
                                "round_number": round_number,
                                "player_id": player_id,
                                "team_id": team_id,
                                "side": team.get("side"),
                                "x": player_position[0] if player_position else None,
                                "y": player_position[1] if player_position else None,
                                "alive": player.get("alive") if isinstance(player.get("alive"), bool) else None,
                            }
                    snapshots_by_round[plant_key] = snapshot_rows
            elif event_type == "player-completed-defuseBomb":
                round_record["defused"] = True
            elif event_type == "game-ended-round":
                round_record["ended"] = True

            if event_type == "player-used-ability":
                ability_event_context[event.get("id")] = {
                    "game_id": game_id,
                    "series_id": series_id,
                    "session": session,
                    "round_number": round_number,
                    "t_s": t_s,
                    "occurred_at": occurred_at,
                }

    for round_record in rounds_by_key.values():
        if round_record["defused"] or round_record["win_condition"] in {
            "bombDefused",
            "bombExploded",
        }:
            round_record["planted"] = True
        plant_time = round_record["plant_time_s"]
        round_end = round_record["round_end_s"]
        round_record["planted_before_outcome"] = bool(
            round_record["planted"]
            and plant_time is not None
            and round_end is not None
            and plant_time < round_end
        )

    for round_key, round_record in rounds_by_key.items():
        if not round_record["planted_before_outcome"]:
            continue
        plant_events = plant_events_by_round.get(round_key, [])
        direct_event = next(
            (
                candidate
                for candidate in plant_events
                if _position(
                    ((candidate["actor"].get("state") or {}).get("game") or {}).get(
                        "position"
                    )
                )
                is not None
            ),
            None,
        )
        if direct_event is not None:
            position, source, confidence = infer_plant_position(
                direct_event["actor"], direct_event["game_state"]
            )
        else:
            planter_event = next(
                (
                    candidate
                    for candidate in plant_events
                    if candidate["actor"].get("type") != "team"
                    and candidate["actor"].get("id") is not None
                ),
                plant_events[0] if plant_events else None,
            )
            planter_actor = planter_event["actor"] if planter_event else {}
            plant_timestamp = plant_events[0]["timestamp"] if plant_events else None
            snapshot_planter_position = _nearest_planter_snapshot(
                planter_actor,
                plant_timestamp,
                player_positions_by_round.get(round_key, []),
            )

            defuser_candidates = [
                candidate
                for candidate in defuser_positions_by_round.get(round_key, [])
                if plant_timestamp is None
                or candidate[0] is None
                or candidate[0] >= plant_timestamp
            ]
            defuser_candidates.sort(
                key=lambda candidate: (
                    candidate[1] != "defuser_start",
                    candidate[0] if candidate[0] is not None else float("inf"),
                )
            )
            defuser_position = (
                defuser_candidates[0][2] if defuser_candidates else None
            )
            defuser_source = (
                defuser_candidates[0][1] if defuser_candidates else "defuser_event"
            )

            spike_candidates = [
                candidate
                for candidate in spike_positions_by_round.get(round_key, [])
                if plant_timestamp is None
                or candidate[0] is None
                or candidate[0] >= plant_timestamp
            ]
            if plant_timestamp is not None:
                spike_candidates.sort(
                    key=lambda candidate: (
                        abs(candidate[0] - plant_timestamp)
                        if candidate[0] is not None
                        else float("inf")
                    )
                )
            spike_position = spike_candidates[0][1] if spike_candidates else None

            centroid_event = max(
                plant_events,
                key=lambda candidate: len(_state_player_positions(candidate["game_state"])),
                default=None,
            )
            centroid_state = centroid_event["game_state"] if centroid_event else None
            position, source, confidence = infer_plant_position(
                planter_actor,
                centroid_state,
                snapshot_planter_position=snapshot_planter_position,
                defuser_position=defuser_position,
                defuser_source=defuser_source,
                spike_position=spike_position,
            )

        round_record["plant_position_source"] = source
        round_record["plant_position_confidence"] = confidence
        round_record["plant_x"] = position[0] if position is not None else None
        round_record["plant_y"] = position[1] if position is not None else None
        round_record["_plant_position"] = position

    dropped_rounds_by_game = defaultdict(int)
    for (session, game_id, _), round_record in rounds_by_key.items():
        metadata = game_meta.get((session, game_id), {})
        if not _boolean(metadata.get("session_valid")):
            continue
        team_ids = {metadata.get("team1_id"), metadata.get("team2_id")}
        if round_record.get("winner") not in team_ids:
            dropped_rounds_by_game[(session, game_id)] += 1
    for game_row in game_rows:
        game_key = (game_row["session"], game_row["game_id"])
        game_row["unscored_rounds_dropped"] = dropped_rounds_by_game[game_key]

    normalized_rounds, round_number_map = _normalize_completed_rounds(rounds_by_key, game_meta)
    kills = _normalize_first_kills(_remap_event_rows(kills, round_number_map))
    round_start_players = _remap_event_rows(
        [row for rows in round_start_players_by_round.values() for row in rows],
        round_number_map,
    )
    player_events = _remap_event_rows(player_events, round_number_map)
    snapshot_rows = [
        row
        for source_key, player_rows in snapshots_by_round.items()
        if rounds_by_key[source_key]["planted_before_outcome"]
        for row in player_rows.values()
    ]
    snapshots = _remap_event_rows(snapshot_rows, round_number_map)
    economy_rows = _remap_event_rows(list(economy_by_key.values()), round_number_map)
    normalized_event_context = {}
    excluded_cast_event_ids = set()
    for event_id, context in ability_event_context.items():
        normalized_context = context.copy()
        source_round = normalized_context.get("round_number")
        if source_round is not None:
            source_key = (
                normalized_context["session"],
                normalized_context["game_id"],
                source_round,
            )
            mapped_number = round_number_map.get(source_key)
            if mapped_number is None:
                excluded_cast_event_ids.add(str(event_id))
                continue
            normalized_context["round_number"] = mapped_number
        normalized_event_context[event_id] = normalized_context

    for round_record in normalized_rounds.values():
        position = round_record.pop("_plant_position", None)
        if position is None:
            continue
        in_region = inside_named_site_region(
            position[0], position[1], round_record["_map"]
        )
        if round_record["plant_position_source"] == "alive_attacker_centroid":
            site, confidence, rejected = assign_centroid_site(
                position[0], position[1], round_record["_map"]
            )
            site_source = "centroid_rejected" if rejected else "inferred"
        else:
            site, confidence = assign_named_site(
                position[0], position[1], round_record["_map"]
            )
            site_source = "inferred"
        if not in_region and site_source != "centroid_rejected":
            site_source = "nearest_outside_region"
        round_record["plant_site"] = site
        round_record["plant_site_source"] = site_source
        round_record["plant_site_confidence"] = confidence
        round_record["plant_site_in_region"] = in_region

    game_session_by_id = {
        str(row.get("game_id")): _integer(row.get("session")) or 1 for row in game_metadata_rows
    }
    supplement_path = root / (series_row.get("ability_supplement") or "")
    casts = parse_casts(
        supplement_path,
        series_id=series_id,
        event_context=normalized_event_context,
        game_session_by_id=game_session_by_id,
        excluded_event_ids=excluded_cast_event_ids,
    )

    public_rounds = []
    for row in sorted(normalized_rounds.values(), key=lambda item: (item["session"], item["game_id"], item["round_number"])):
        row.pop("_map", None)
        row.pop("_plant_position", None)
        public_rounds.append(row)

    return {
        "series": _frame([_series_row(series_row, game_metadata_rows, series_id)], SERIES_SCHEMA),
        "games": _frame(game_rows, GAMES_SCHEMA),
        "rounds": _frame(public_rounds, ROUNDS_SCHEMA),
        "kills": _frame(kills, KILLS_SCHEMA),
        "casts": casts,
        "plant_snapshots": _frame(snapshots, PLANT_SNAPSHOTS_SCHEMA),
        "economy": _frame(economy_rows, ECONOMY_SCHEMA),
        "round_start_players": _frame(round_start_players, ROUND_START_PLAYERS_SCHEMA),
        "player_events": _frame(player_events, PLAYER_EVENTS_SCHEMA),
    }