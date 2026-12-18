"""HTTP routes and stable error translation for the Counterplay API."""

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse

from counterplay.maps import (
    cached_map_metadata,
    minimap_path,
    site_regions,
    supported_maps,
)
from counterplay.api.schemas import (
    AdherenceRequest,
    AdherenceResponse,
    BreakdownResponse,
    ErrorResponse,
    HealthResponse,
    MapResponse,
    SeriesResponse,
    SeriesSummary,
    StressTestRequest,
    StressTestResponse,
    TeamSummary,
    TeamsResponse,
)
from counterplay.api.notes import generate_optional_notes
from counterplay.api.store import ApiDataStore
from counterplay.stats.adherence import build_adherence_scorecard
from counterplay.stats.breakdown import build_series_breakdown
from counterplay.stats.stress_test import run_stress_test, validate_request


router = APIRouter(
    responses={
        400: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    }
)


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, detail: str):
        self.status_code = status_code
        self.code = code
        self.detail = detail


def _with_optional_notes(response: Any):
    notes = generate_optional_notes(
        response.model_dump(mode="json", exclude_none=True)
    )
    if notes is not None:
        response.notes = notes
    return response


def _store_from_request(request: Request) -> ApiDataStore:
    store = getattr(request.app.state, "api_store", None)
    return store if isinstance(store, ApiDataStore) else ApiDataStore()


def _require_ready(request: Request) -> ApiDataStore:
    store = _store_from_request(request)
    if not store.ready:
        details = ", ".join(store.missing_inputs)
        raise ApiError(
            503,
            "data_unavailable",
            f"Required processed inputs are unavailable: {details}",
        )
    return store


def _identity_matches(identity: str, team_id: str, name: str) -> bool:
    requested = identity.strip().casefold()
    return team_id.casefold() == requested or name.casefold() == requested


def _team_catalog(store: ApiDataStore) -> list[TeamSummary]:
    name_counts: dict[str, Counter[str]] = defaultdict(Counter)
    for frame_name in ("series", "games"):
        frame = getattr(store, frame_name)
        if frame is None:
            continue
        for row in frame.to_dicts():
            for suffix in ("a", "b"):
                team_id = row.get(f"team_{suffix}")
                if not isinstance(team_id, str) or not team_id.strip():
                    continue
                name = row.get(f"team_{suffix}_name")
                if isinstance(name, str) and name.strip():
                    name_counts[team_id][name.strip()] += 1
                else:
                    name_counts[team_id][team_id] += 1
    teams = [
        TeamSummary(
            team_id=team_id,
            name=sorted(
                names.items(), key=lambda item: (-item[1], item[0].casefold())
            )[0][0],
        )
        for team_id, names in name_counts.items()
        if names
    ]
    return sorted(teams, key=lambda team: (team.name.casefold(), team.team_id))


def _series_records(store: ApiDataStore) -> list[SeriesSummary]:
    rows_by_id: dict[str, dict[str, Any]] = {}
    if store.series is not None:
        for row in store.series.to_dicts():
            series_id = row.get("series_id")
            if isinstance(series_id, str) and series_id:
                rows_by_id[series_id] = dict(row)

    games_by_series: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if store.games is not None:
        for game in store.games.to_dicts():
            series_id = game.get("series_id")
            if isinstance(series_id, str) and series_id:
                games_by_series[series_id].append(game)
                rows_by_id.setdefault(series_id, {"series_id": series_id})

    records = []
    for series_id, series_row in rows_by_id.items():
        games = games_by_series.get(series_id, [])
        identities: dict[str, Counter[str]] = defaultdict(Counter)
        for source in [series_row, *games]:
            for suffix in ("a", "b"):
                team_id = source.get(f"team_{suffix}")
                if not isinstance(team_id, str) or not team_id.strip():
                    continue
                name = source.get(f"team_{suffix}_name")
                identities[team_id][
                    name.strip() if isinstance(name, str) and name.strip() else team_id
                ] += 1
        teams = [
            TeamSummary(
                team_id=team_id,
                name=sorted(
                    names.items(), key=lambda item: (-item[1], item[0].casefold())
                )[0][0],
            )
            for team_id, names in identities.items()
            if names
        ]
        teams.sort(key=lambda team: (team.name.casefold(), team.team_id))
        maps = sorted(
            {
                game["map"].strip()
                for game in games
                if isinstance(game.get("map"), str) and game["map"].strip()
            },
            key=str.casefold,
        )
        records.append(
            SeriesSummary(
                series_id=series_id,
                date=series_row.get("date"),
                tournament=series_row.get("tournament"),
                teams=teams,
                opponent=None,
                maps=maps,
            )
        )
    return sorted(
        records,
        key=lambda item: (item.date or "", item.series_id),
        reverse=True,
    )


@router.get("/health", response_model=HealthResponse)
def health(request: Request) -> HealthResponse:
    store = _store_from_request(request)
    return HealthResponse(
        status="ready" if store.ready else "not_ready",
        ready=store.ready,
        processed_inputs_loaded=store.processed_inputs_loaded,
        oof_artifacts_loaded=store.oof_artifacts_loaded,
        missing_inputs=store.missing_inputs,
        load_errors=store.load_errors,
    )


@router.get("/teams", response_model=TeamsResponse)
def teams(request: Request) -> TeamsResponse:
    store = _require_ready(request)
    return TeamsResponse(teams=_team_catalog(store))


@router.get("/series", response_model=SeriesResponse)
def series(
    request: Request,
    team: str | None = Query(default=None, min_length=1),
) -> SeriesResponse:
    store = _require_ready(request)
    records = _series_records(store)
    if team is None:
        return SeriesResponse(series=records)

    catalog = _team_catalog(store)
    matching_teams = [
        item for item in catalog if _identity_matches(team, item.team_id, item.name)
    ]
    if not matching_teams:
        raise ApiError(404, "unknown_team", f"Unknown team: {team}")
    matching_ids = {item.team_id for item in matching_teams}
    filtered = []
    for record in records:
        selected = [item for item in record.teams if item.team_id in matching_ids]
        if not selected:
            continue
        if len(selected) != 1:
            raise ApiError(400, "ambiguous_team", f"Team identity is ambiguous: {team}")
        opponents = [item.name for item in record.teams if item.team_id != selected[0].team_id]
        filtered.append(
            record.model_copy(
                update={"opponent": opponents[0] if len(opponents) == 1 else None}
            )
        )
    return SeriesResponse(series=filtered)


def _matching_team_ids(identity: str, games: list[dict[str, Any]]) -> set[str]:
    requested = identity.strip().casefold()
    return {
        team_id
        for game in games
        if game.get("session_valid") is True
        for team_id, team_name in (
            (game.get("team_a"), game.get("team_a_name")),
            (game.get("team_b"), game.get("team_b_name")),
        )
        if isinstance(team_id, str)
        and (
            team_id.casefold() == requested
            or isinstance(team_name, str)
            and team_name.strip().casefold() == requested
        )
    }


def _resolve_series_team(
    identity: str, series_games: list[dict[str, Any]], all_games: list[dict[str, Any]]
) -> str:
    global_matches = _matching_team_ids(identity, all_games)
    if not global_matches:
        raise ApiError(404, "unknown_team", f"Unknown team: {identity}")
    series_matches = _matching_team_ids(identity, series_games)
    if not series_matches:
        raise ApiError(
            400,
            "team_not_in_series",
            f"Team {identity!r} did not play in the selected series",
        )
    if len(series_matches) != 1:
        raise ApiError(
            400,
            "ambiguous_team",
            f"Team identity is ambiguous in the selected series: {identity}",
        )
    return next(iter(series_matches))


def _canonical_map_name(name: str) -> str:
    canonical = next(
        (candidate for candidate in supported_maps() if candidate.casefold() == name.strip().casefold()),
        None,
    )
    if canonical is None:
        raise ApiError(404, "unknown_map", f"Unknown map: {name}")
    return canonical


@router.get(
    "/series/{series_id}/breakdown",
    response_model=BreakdownResponse,
    response_model_exclude_unset=True,
)
def series_breakdown(
    series_id: str,
    request: Request,
    team: str = Query(min_length=1),
) -> BreakdownResponse:
    store = _require_ready(request)
    all_games = store.games.to_dicts()
    series_games = [
        game for game in all_games if str(game.get("series_id")) == series_id
    ]
    if not series_games:
        raise ApiError(404, "unknown_series", f"Unknown series: {series_id}")
    if not team.strip():
        raise ApiError(422, "validation_error", "team must not be blank")
    team_id = _resolve_series_team(team, series_games, all_games)
    try:
        result = build_series_breakdown(
            series_id,
            team_id,
            store.games,
            store.rounds,
            store.kills,
            store.pre_round_oof,
            store.in_round_oof,
        )
    except ValueError as exc:
        if "no scored rounds" in str(exc) or "has no valid rounds" in str(exc):
            raise ApiError(404, "series_has_no_scored_rounds", str(exc)) from exc
        raise ApiError(
            503,
            "analytics_unavailable",
            "Breakdown could not be computed from the loaded analytics data",
        ) from exc
    return _with_optional_notes(BreakdownResponse.model_validate(result))


def _stress_error(exc: ValueError, store: ApiDataStore, selected_series_id: str | None):
    message = str(exc)
    lowered = message.casefold()
    if "unknown map" in lowered or "unknown site" in lowered:
        raise ApiError(404, "unknown_map_or_site", message) from exc
    if "unknown team" in lowered or "unknown opponent" in lowered:
        raise ApiError(404, "unknown_team", message) from exc
    if "team and opponent must be different" in lowered:
        raise ApiError(400, "invalid_team_selection", message) from exc
    if "selected series chronology is ambiguous" in lowered:
        if selected_series_id is not None and not any(
            str(row.get("series_id")) == selected_series_id
            for row in store.series.to_dicts()
        ):
            raise ApiError(
                404, "unknown_series", f"Unknown series: {selected_series_id}"
            ) from exc
        raise ApiError(400, "invalid_series_chronology", message) from exc
    if "must be a non-empty string" in lowered or "plant_time_window" in lowered:
        raise ApiError(422, "validation_error", message) from exc
    raise ApiError(
        503,
        "analytics_unavailable",
        "Stress test could not be computed from the loaded analytics data",
    ) from exc


@router.post(
    "/plan/stress-test",
    response_model=StressTestResponse,
    response_model_exclude_unset=True,
)
def stress_test(body: StressTestRequest, request: Request) -> StressTestResponse:
    store = _require_ready(request)
    markers = [marker.model_dump(exclude_none=True) for marker in body.markers]
    try:
        validated = validate_request(
            body.map_name,
            body.team,
            body.opponent,
            body.planned_side,
            body.site,
            plant_time_window=body.plant_time_window,
            markers=markers,
            selected_series_id=body.selected_series_id,
        )
    except ValueError as exc:
        _stress_error(exc, store, body.selected_series_id)
    try:
        result = run_stress_test(
            store.games,
            store.rounds,
            store.series,
            store.plant_snapshots,
            store.kills,
            validated,
        )
    except ValueError as exc:
        _stress_error(exc, store, body.selected_series_id)
    return _with_optional_notes(StressTestResponse.model_validate(result))


def _adherence_error(exc: ValueError) -> None:
    message = str(exc)
    lowered = message.casefold()
    if "unknown team" in lowered or "unknown series" in lowered or "series has no valid games" in lowered:
        raise ApiError(404, "unknown_resource", message) from exc
    if "did not play in series" in lowered or "ambiguous team" in lowered:
        raise ApiError(400, "invalid_selection", message) from exc
    raise ApiError(422, "validation_error", message) from exc


@router.post(
    "/plan/adherence",
    response_model=AdherenceResponse,
    response_model_exclude_unset=True,
)
def adherence(body: AdherenceRequest, request: Request) -> AdherenceResponse:
    store = _require_ready(request)
    map_name = body.map_name
    if map_name is not None:
        map_name = _canonical_map_name(map_name)
        if not any(
            region.site.casefold() == body.plan.target_site.strip().casefold()
            for region in site_regions(map_name)
        ):
            raise ApiError(
                404,
                "unknown_site",
                f"Unknown site {body.plan.target_site!r} for map {map_name}",
            )
    if body.series_id is not None and not any(
        str(row.get("series_id")) == body.series_id
        for row in store.series.to_dicts()
    ):
        raise ApiError(404, "unknown_series", f"Unknown series: {body.series_id}")
    try:
        result = build_adherence_scorecard(
            store.games,
            store.rounds,
            store.kills,
            store.player_events,
            store.plant_snapshots,
            team=body.team,
            plan=body.plan.model_dump(),
            series_id=body.series_id,
            map_name=map_name,
        )
    except ValueError as exc:
        _adherence_error(exc)
    return _with_optional_notes(AdherenceResponse.model_validate(result))


@router.get("/maps/{name}", response_model=MapResponse)
def map_metadata(name: str) -> MapResponse:
    try:
        metadata = cached_map_metadata(name)
    except FileNotFoundError as exc:
        raise ApiError(
            404, "unknown_map", f"Unknown or uncached map: {name}"
        ) from exc
    except ValueError as exc:
        if "Unknown map name" in str(exc) or "No named site regions" in str(exc):
            raise ApiError(404, "unknown_map", f"Unknown or uncached map: {name}") from exc
        raise ApiError(503, "map_cache_unavailable", "Cached map metadata is unavailable") from exc
    return MapResponse(
        **metadata,
        image_url=f"/maps/{metadata['map_name']}/image",
    )


@router.get(
    "/maps/{name}/image",
    response_class=FileResponse,
    responses={200: {"content": {"image/png": {}}}},
)
def map_image(name: str) -> FileResponse:
    try:
        metadata = cached_map_metadata(name)
        path: Path = minimap_path(metadata["map_name"])
    except FileNotFoundError as exc:
        raise ApiError(
            404,
            "map_image_not_found",
            f"Cached image is unavailable for map: {name}",
        ) from exc
    except ValueError as exc:
        if "Unknown map name" in str(exc) or "No named site regions" in str(exc):
            raise ApiError(404, "unknown_map", f"Unknown or uncached map: {name}") from exc
        raise ApiError(503, "map_cache_unavailable", "Cached map metadata is unavailable") from exc
    return FileResponse(path, media_type="image/png")