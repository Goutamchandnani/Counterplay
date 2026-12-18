"""Pure matching and chronology helpers for the offline plan stress test."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
import math
import re
from typing import Any

import polars as pl

from counterplay.maps import game_to_minimap, site_regions, supported_maps


@dataclass(frozen=True)
class StressTestRequest:
    map_name: str
    team: str
    opponent: str
    planned_side: str
    site: str
    plant_time_window: tuple[float, float] | None = None
    markers: tuple[dict[str, Any], ...] = ()
    selected_series_id: str | None = None


def _required_text(name: str, value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _map_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def validate_request(
    map_name: str,
    team: str,
    opponent: str,
    planned_side: str,
    site: str,
    plant_time_window: Sequence[float] | None = None,
    markers: Sequence[Mapping[str, Any]] | None = None,
    selected_series_id: str | None = None,
) -> StressTestRequest:
    """Normalize and validate a plan request against the local map cache."""
    requested_map = _required_text("map_name", map_name)
    canonical_map = next(
        (
            name
            for name in supported_maps()
            if _map_key(name) == _map_key(requested_map)
        ),
        None,
    )
    if canonical_map is None:
        raise ValueError(f"unknown map: {requested_map}")

    requested_team = _required_text("team", team)
    requested_opponent = _required_text("opponent", opponent)
    if requested_team.casefold() == requested_opponent.casefold():
        raise ValueError("team and opponent must be different teams")

    side = _required_text("planned_side", planned_side).casefold()
    if side not in {"attack", "defense"}:
        raise ValueError("planned_side must be 'attack' or 'defense'")

    requested_site = _required_text("site", site)
    matching_site = next(
        (
            region.site
            for region in site_regions(canonical_map)
            if region.site.casefold() == requested_site.casefold()
        ),
        None,
    )
    if matching_site is None:
        raise ValueError(f"unknown site {requested_site!r} for map {canonical_map}")

    normalized_window = None
    if plant_time_window is not None:
        if (
            isinstance(plant_time_window, (str, bytes))
            or not isinstance(plant_time_window, Sequence)
            or len(plant_time_window) != 2
        ):
            raise ValueError("plant_time_window must contain exactly two finite bounds")
        try:
            lower, upper = (float(value) for value in plant_time_window)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "plant_time_window must contain exactly two finite bounds"
            ) from exc
        if not math.isfinite(lower) or not math.isfinite(upper) or lower > upper:
            raise ValueError("plant_time_window bounds must be finite and ordered")
        normalized_window = (lower, upper)

    if markers is None:
        normalized_markers = ()
    elif isinstance(markers, (str, bytes)) or not isinstance(markers, Sequence):
        raise ValueError("markers must be a sequence of display-only marker objects")
    elif any(not isinstance(marker, Mapping) for marker in markers):
        raise ValueError("markers must be a sequence of display-only marker objects")
    else:
        normalized_markers = tuple(dict(marker) for marker in markers)

    normalized_series_id = None
    if selected_series_id is not None:
        normalized_series_id = _required_text("selected_series_id", selected_series_id)

    return StressTestRequest(
        map_name=canonical_map,
        team=requested_team,
        opponent=requested_opponent,
        planned_side=side,
        site=matching_site,
        plant_time_window=normalized_window,
        markers=normalized_markers,
        selected_series_id=normalized_series_id,
    )


def _parse_series_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _parse_started_at(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _selected_series_cutoff(
    selected_series_id: str,
    games: list[dict[str, Any]],
    series_by_id: dict[str, list[dict[str, Any]]],
) -> tuple[date, datetime]:
    selected_series = series_by_id.get(selected_series_id, [])
    if len(selected_series) != 1:
        raise ValueError(
            f"selected series chronology is ambiguous: {selected_series_id}"
        )
    selected_date = _parse_series_date(selected_series[0].get("date"))
    valid_games = [
        game
        for game in games
        if str(game.get("series_id")) == selected_series_id
        and game.get("session_valid") is True
    ]
    start_times = [_parse_started_at(game.get("started_at")) for game in valid_games]
    if (
        selected_date is None
        or not valid_games
        or any(start_time is None for start_time in start_times)
    ):
        raise ValueError(
            f"selected series chronology is ambiguous: {selected_series_id}"
        )
    return selected_date, min(start_times)


def _is_strictly_before_cutoff(
    candidate_game: dict[str, Any],
    candidate_series: dict[str, Any] | None,
    cutoff_date: date,
    cutoff_started_at: datetime,
) -> bool:
    if candidate_series is None:
        return False
    candidate_date = _parse_series_date(candidate_series.get("date"))
    candidate_started_at = _parse_started_at(candidate_game.get("started_at"))
    if candidate_date is None or candidate_started_at is None:
        return False
    return candidate_date <= cutoff_date and candidate_started_at < cutoff_started_at


def _identity_matches(identity: str, team_id: Any, team_name: Any) -> bool:
    requested = identity.strip().casefold()
    return any(
        isinstance(value, str) and value.strip().casefold() == requested
        for value in (team_id, team_name)
    )


def _identity_team_ids(identity: str, games: Sequence[Mapping[str, Any]]) -> set[str]:
    team_ids = set()
    for game in games:
        for team_id, team_name in (
            (game.get("team_a"), game.get("team_a_name")),
            (game.get("team_b"), game.get("team_b_name")),
        ):
            if isinstance(team_id, str) and _identity_matches(
                identity, team_id, team_name
            ):
                team_ids.add(team_id)
    return team_ids


def _match_candidate_rounds(
    games: pl.DataFrame,
    rounds: pl.DataFrame,
    series: pl.DataFrame,
    request: StressTestRequest,
    *,
    all_opponents: bool = False,
) -> list[dict[str, Any]]:
    """Select valid rounds matching the plan's map, role, site and time."""
    if not isinstance(request, StressTestRequest):
        raise TypeError("request must be a validated StressTestRequest")

    valid_games = [
        game for game in games.to_dicts() if game.get("session_valid") is True
    ]
    team_ids = _identity_team_ids(request.team, valid_games)
    opponent_identity_ids = _identity_team_ids(request.opponent, valid_games)
    if not team_ids:
        raise ValueError(f"unknown team: {request.team}")
    if not opponent_identity_ids:
        raise ValueError(f"unknown opponent: {request.opponent}")
    if team_ids & opponent_identity_ids:
        raise ValueError("team and opponent must be different teams")

    game_by_key = {
        (str(game["game_id"]), game["session"]): game for game in valid_games
    }
    series_by_id: dict[str, list[dict[str, Any]]] = {}
    for row in series.to_dicts():
        series_by_id.setdefault(str(row["series_id"]), []).append(row)

    cutoff = None
    if request.selected_series_id is not None:
        cutoff = _selected_series_cutoff(
            request.selected_series_id, list(game_by_key.values()), series_by_id
        )
    cutoff_date, cutoff_started_at = cutoff if cutoff is not None else (None, None)

    matches = []
    for round_row in rounds.to_dicts():
        game_key = (str(round_row["game_id"]), round_row["session"])
        game = game_by_key.get(game_key)
        if game is None:
            continue
        game_series_id = str(game["series_id"])
        if str(round_row.get("series_id")) != game_series_id:
            continue
        if _map_key(str(game.get("map") or "")) != _map_key(request.map_name):
            continue

        if request.selected_series_id is not None:
            if game_series_id == request.selected_series_id:
                continue
            candidate_series_rows = series_by_id.get(game_series_id, [])
            if not _is_strictly_before_cutoff(
                game,
                candidate_series_rows[0] if len(candidate_series_rows) == 1 else None,
                cutoff_date,
                cutoff_started_at,
            ):
                continue

        if round_row.get("planted_before_outcome") is not True:
            continue
        plant_site = round_row.get("plant_site")
        if (
            not isinstance(plant_site, str)
            or plant_site.casefold() != request.site.casefold()
        ):
            continue
        if request.plant_time_window is not None:
            plant_time = round_row.get("plant_time_s")
            try:
                plant_time = float(plant_time)
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(plant_time):
                continue
            lower, upper = request.plant_time_window
            if not lower <= plant_time <= upper:
                continue

        participant_matches = [
            (game.get("team_a"), game.get("team_a_name")),
            (game.get("team_b"), game.get("team_b_name")),
        ]
        if all_opponents:
            opponent_id = None
        else:
            opponent_ids = [
                team_id
                for team_id, team_name in participant_matches
                if _identity_matches(request.opponent, team_id, team_name)
            ]
            if len(opponent_ids) != 1:
                continue
            opponent_id = opponent_ids[0]
        attacking_team = round_row.get("attacking_team")
        winner = round_row.get("winner")
        participant_ids = [team_id for team_id, _ in participant_matches]
        if (
            any(
                not isinstance(team_id, str) or not team_id
                for team_id in participant_ids
            )
            or len(set(participant_ids)) != 2
            or attacking_team not in participant_ids
            or winner not in participant_ids
        ):
            continue
        defending_team_ids = [
            team_id
            for team_id, _ in participant_matches
            if team_id != attacking_team
        ]
        if len(defending_team_ids) != 1:
            continue
        if not all_opponents:
            opponent_attacks = attacking_team == opponent_id
            if request.planned_side == "attack" and opponent_attacks:
                continue
            if request.planned_side == "defense" and not opponent_attacks:
                continue

        series_rows = series_by_id.get(game_series_id, [])
        series_date = series_rows[0].get("date") if len(series_rows) == 1 else None
        plan_side_won = (
            winner == attacking_team
            if request.planned_side == "attack"
            else winner != attacking_team
        )
        matches.append(
            {
                **round_row,
                "map": game.get("map"),
                "game_started_at": game.get("started_at"),
                "series_date": series_date,
                "opponent_team_id": opponent_id,
                "defending_team_id": defending_team_ids[0],
                "team_a_id": game.get("team_a"),
                "team_b_id": game.get("team_b"),
                "planned_side": request.planned_side,
                "plan_side_won": plan_side_won,
            }
        )

    matches.sort(
        key=lambda row: (
            str(row.get("series_date") or ""),
            str(row.get("game_started_at") or ""),
            str(row.get("game_id") or ""),
            int(row.get("round_number") or 0),
        )
    )
    return matches


def _wilson_interval(wins: int, n: int) -> tuple[float | None, float | None]:
    """Return the two-sided 95% Wilson score interval for a binomial rate."""
    if (
        isinstance(wins, bool)
        or isinstance(n, bool)
        or not isinstance(wins, int)
        or not isinstance(n, int)
    ):
        raise ValueError("wins and n must be integers")
    if n < 0 or wins < 0 or wins > n:
        raise ValueError("wins and n must satisfy 0 <= wins <= n")
    if n == 0:
        return None, None

    z = 1.959963984540054
    z_squared = z * z
    rate = wins / n
    denominator = 1 + z_squared / n
    center = (rate + z_squared / (2 * n)) / denominator
    margin = (
        z
        * math.sqrt(rate * (1 - rate) / n + z_squared / (4 * n * n))
        / denominator
    )
    return center - margin, center + margin


def _sample_statistics(matches: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    n = len(matches)
    wins = sum(row["plan_side_won"] is True for row in matches)
    lower, upper = _wilson_interval(wins, n)
    return {
        "wins": wins,
        "n": n,
        "win_rate": wins / n if n else None,
        "wilson_95_ci": {"lower": lower, "upper": upper},
    }


def _finite_coordinates(x: Any, y: Any) -> tuple[float, float] | None:
    if x is None or y is None:
        return None
    try:
        point = float(x), float(y)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(value) for value in point):
        return None
    return point


def _finite_time(value: Any) -> float | None:
    if value is None:
        return None
    try:
        time_s = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return time_s if math.isfinite(time_s) else None


def _enrich_observed_positions(
    matches: Sequence[Mapping[str, Any]],
    plant_snapshots: pl.DataFrame,
    kills: pl.DataFrame,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Map only recorded defender snapshots and kill-event positions to pixels."""
    matching_keys = {
        (row["game_id"], row["session"], row["round_number"]): row
        for row in matches
    }
    defenders = []
    for snapshot in plant_snapshots.to_dicts():
        key = (snapshot["game_id"], snapshot["session"], snapshot["round_number"])
        match = matching_keys.get(key)
        if (
            match is None
            or snapshot.get("team_id") != match["defending_team_id"]
            or snapshot.get("alive") is not True
        ):
            continue
        point = _finite_coordinates(snapshot.get("x"), snapshot.get("y"))
        if point is None:
            continue
        minimap_x, minimap_y = game_to_minimap(*point, match["map"])
        defenders.append(
            {
                "game_id": snapshot["game_id"],
                "series_id": snapshot.get("series_id", match["series_id"]),
                "session": snapshot["session"],
                "round_number": snapshot["round_number"],
                "player_id": snapshot.get("player_id"),
                "team_id": snapshot.get("team_id"),
                "alive": snapshot.get("alive"),
                "plant_time_s": match.get("plant_time_s"),
                "source": "plant_snapshot",
                "game_x": point[0],
                "game_y": point[1],
                "minimap_x": minimap_x,
                "minimap_y": minimap_y,
            }
        )

    kill_locations = []
    for kill in kills.to_dicts():
        key = (kill["game_id"], kill["session"], kill["round_number"])
        match = matching_keys.get(key)
        if match is None:
            continue
        event_time_s = _finite_time(kill.get("t_s"))
        outcome_time_s = _finite_time(match.get("round_end_s"))
        if (
            event_time_s is None
            or outcome_time_s is None
            or event_time_s > outcome_time_s
        ):
            continue

        plant_time_s = _finite_time(match.get("plant_time_s"))
        phase = (
            None
            if plant_time_s is None
            else "pre_plant"
            if event_time_s < plant_time_s
            else "post_plant"
        )
        killer_team_id = kill.get("killer_team_id")
        victim_team_id = kill.get("victim_team_id")

        def side_for_team(team_id: Any) -> str | None:
            if team_id == match["attacking_team"]:
                return "attacker"
            if team_id == match["defending_team_id"]:
                return "defender"
            return None

        killer_side = side_for_team(killer_team_id)
        victim_side = side_for_team(victim_team_id)
        for role, player_column, x_column, y_column in (
            ("killer", "killer_id", "killer_x", "killer_y"),
            ("victim", "victim_id", "victim_x", "victim_y"),
        ):
            point = _finite_coordinates(kill.get(x_column), kill.get(y_column))
            if point is None:
                continue
            minimap_x, minimap_y = game_to_minimap(*point, match["map"])
            kill_locations.append(
                {
                    "game_id": kill["game_id"],
                    "series_id": kill.get("series_id", match["series_id"]),
                    "session": kill["session"],
                    "round_number": kill["round_number"],
                    "event_id": kill.get("grid_event_id"),
                    "occurred_at": kill.get("occurred_at"),
                    "time_s": event_time_s,
                    "player_id": kill.get(player_column),
                    "killer_team_id": killer_team_id,
                    "victim_team_id": victim_team_id,
                    "killer_side": killer_side,
                    "victim_side": victim_side,
                    "position_role": role,
                    "phase": phase,
                    "outcome_time_s": outcome_time_s,
                    "source": "kill_event",
                    "game_x": point[0],
                    "game_y": point[1],
                    "minimap_x": minimap_x,
                    "minimap_y": minimap_y,
                }
            )
    return defenders, kill_locations


def run_stress_test(
    games: pl.DataFrame,
    rounds: pl.DataFrame,
    series: pl.DataFrame,
    plant_snapshots: pl.DataFrame,
    kills: pl.DataFrame,
    request: StressTestRequest,
) -> dict[str, Any]:
    """Compute opponent and league results plus observed minimap positions."""
    matches = _match_candidate_rounds(games, rounds, series, request)
    league_matches = _match_candidate_rounds(
        games, rounds, series, request, all_opponents=True
    )
    opponent_stats = _sample_statistics(matches)
    league_stats = _sample_statistics(league_matches)
    low_sample = opponent_stats["n"] < 8
    fallback = None
    if low_sample:
        fallback = {
            "source": "league_baseline",
            "label": "League baseline fallback: fewer than 8 opponent rounds",
            "win_rate": league_stats["win_rate"],
            "n": league_stats["n"],
        }
    defenders, kill_locations = _enrich_observed_positions(
        matches, plant_snapshots, kills
    )
    return {
        **opponent_stats,
        "league_baseline": {
            "wins": league_stats["wins"],
            "n": league_stats["n"],
            "win_rate": league_stats["win_rate"],
        },
        "low_sample": low_sample,
        "fallback": fallback,
        "matched_rounds": [
            {
                "game_id": row["game_id"],
                "series_id": row["series_id"],
                "session": row["session"],
                "round_number": row["round_number"],
                "plan_side_won": row["plan_side_won"],
                "plant_time_s": row.get("plant_time_s"),
            }
            for row in matches
        ],
        "defender_positions": defenders,
        "kill_locations": kill_locations,
        "markers": [dict(marker) for marker in request.markers],
        "plan": {
            "map": request.map_name,
            "team": request.team,
            "opponent": request.opponent,
            "side": request.planned_side,
            "site": request.site,
            "plant_time_window": request.plant_time_window,
        },
        "metadata": {
            "matching_rule": (
                "valid opponent rounds on the requested map where the opponent played "
                "opposite the planned side; exact named site; "
                "planted_before_outcome=true; inclusive plant-time bounds when supplied"
            ),
            "sample_caveats": [
                "Opponent and league rates are conditional on a plant occurring "
                "before the round outcome; failed executes without such a plant are "
                "excluded from both rates.",
                "The request team is validated to differ from the opponent, but the "
                "opponent sample includes its rounds against all teams, not only the "
                "request team.",
                "When selected-series chronology is requested, the cutoff is applied "
                "per game: candidate game.started_at must be strictly earlier than "
                "the selected series' earliest valid game start.",
            ],
            "markers_filter_rounds": False,
            "marker_limitation": (
                "Route and utility markers are display-only; GRID positions are "
                "event-sampled and utility landing spots are unavailable."
            ),
        },
    }