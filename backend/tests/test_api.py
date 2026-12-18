import importlib
import time

import polars as pl
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from counterplay.api import create_app
from counterplay.api.schemas import (
    AdherenceResponse,
    AdherenceRequest,
    BreakdownResponse,
    MapResponse,
    SeriesResponse,
    StressTestRequest,
    StressTestResponse,
    TeamsResponse,
)
from counterplay.api.store import ApiDataStore, PROCESSED_DATA_DIR, load_data_store
from counterplay.maps import site_regions, supported_maps


def _synthetic_store() -> ApiDataStore:
    series = pl.DataFrame(
        [
            {
                "series_id": "series-c9",
                "date": "2025-01-02",
                "tournament": "Synthetic Cup",
                "team_a": "c9-id",
                "team_a_name": "Cloud9",
                "team_b": "nrg-id",
                "team_b_name": "NRG",
            },
            {
                "series_id": "series-sen",
                "date": "2025-01-03",
                "tournament": "Synthetic Cup",
                "team_a": "sen-id",
                "team_a_name": "Sentinels",
                "team_b": "nrg-id",
                "team_b_name": "NRG",
            },
        ]
    )
    games = pl.DataFrame(
        [
            {
                "game_id": "game-c9",
                "series_id": "series-c9",
                "session": 1,
                "session_valid": True,
                "map": "Lotus",
                "team_a": "c9-id",
                "team_a_name": "Cloud9",
                "team_b": "nrg-id",
                "team_b_name": "NRG",
                "started_at": "2025-01-02T10:00:00Z",
            },
            {
                "game_id": "game-sen",
                "series_id": "series-sen",
                "session": 1,
                "session_valid": True,
                "map": "Ascent",
                "team_a": "sen-id",
                "team_a_name": "Sentinels",
                "team_b": "nrg-id",
                "team_b_name": "NRG",
                "started_at": "2025-01-03T10:00:00Z",
            },
        ]
    )
    rounds = pl.DataFrame(
        [
            {
                "game_id": "game-c9",
                "series_id": "series-c9",
                "session": 1,
                "round_number": 1,
                "attacking_team": "c9-id",
                "winner": "c9-id",
                "planted_before_outcome": True,
                "plant_site": "B",
                "plant_site_source": "planter_event",
                "plant_site_in_region": True,
                "plant_time_s": 50.0,
                "round_end_s": 100.0,
            },
            {
                "game_id": "game-c9",
                "series_id": "series-c9",
                "session": 1,
                "round_number": 2,
                "attacking_team": "nrg-id",
                "winner": "c9-id",
                "planted_before_outcome": False,
                "plant_site": None,
                "plant_site_source": None,
                "plant_site_in_region": None,
                "plant_time_s": None,
                "round_end_s": 80.0,
            },
            {
                "game_id": "game-sen",
                "series_id": "series-sen",
                "session": 1,
                "round_number": 1,
                "attacking_team": "sen-id",
                "winner": "sen-id",
                "planted_before_outcome": True,
                "plant_site": "B",
                "plant_site_source": "planter_event",
                "plant_site_in_region": True,
                "plant_time_s": 52.0,
                "round_end_s": 90.0,
            },
        ]
    )
    kills = pl.DataFrame(
        [
            {
                "game_id": "game-c9",
                "series_id": "series-c9",
                "session": 1,
                "round_number": 1,
                "t_s": 5.0,
                "occurred_at": "2025-01-02T10:01:00Z",
                "grid_event_id": "kill-c9",
                "killer_id": "c9-player",
                "killer_team_id": "c9-id",
                "victim_id": "nrg-player",
                "victim_team_id": "nrg-id",
                "killer_x": 100.0,
                "killer_y": 200.0,
                "victim_x": 110.0,
                "victim_y": 210.0,
                "first_kill": True,
            },
            {
                "game_id": "game-c9",
                "series_id": "series-c9",
                "session": 1,
                "round_number": 2,
                "t_s": 8.0,
                "occurred_at": "2025-01-02T10:02:00Z",
                "grid_event_id": "kill-nrg",
                "killer_id": "nrg-player",
                "killer_team_id": "nrg-id",
                "victim_id": "c9-player",
                "victim_team_id": "c9-id",
                "killer_x": 120.0,
                "killer_y": 220.0,
                "victim_x": 130.0,
                "victim_y": 230.0,
                "first_kill": True,
            },
            {
                "game_id": "game-sen",
                "series_id": "series-sen",
                "session": 1,
                "round_number": 1,
                "t_s": 6.0,
                "occurred_at": "2025-01-03T10:01:00Z",
                "grid_event_id": "kill-sen",
                "killer_id": "sen-player",
                "killer_team_id": "sen-id",
                "victim_id": "nrg-player",
                "victim_team_id": "nrg-id",
                "killer_x": 140.0,
                "killer_y": 240.0,
                "victim_x": 150.0,
                "victim_y": 250.0,
                "first_kill": True,
            },
        ]
    )
    pre_round_oof = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": 1,
                "round_number": round_number,
                "team_id": team_id,
                "actual_win": int(team_id == winner),
                "oof_probability": probability,
                "fold": fold,
            }
            for game_id, series_id, round_number, attacker, winner, fold, probability in (
                ("game-c9", "series-c9", 1, "c9-id", "c9-id", 0, 0.7),
                ("game-c9", "series-c9", 2, "nrg-id", "c9-id", 0, 0.4),
                ("game-sen", "series-sen", 1, "sen-id", "sen-id", 1, 0.65),
            )
            for team_id in ("c9-id", "nrg-id")
            if game_id == "game-c9"
        ]
        + [
            {
                "game_id": "game-sen",
                "series_id": "series-sen",
                "session": 1,
                "round_number": 1,
                "team_id": team_id,
                "actual_win": int(team_id == "sen-id"),
                "oof_probability": 0.65 if team_id == "sen-id" else 0.35,
                "fold": 1,
            }
            for team_id in ("sen-id", "nrg-id")
        ]
    )
    in_round_oof = pl.DataFrame(
        [
            {
                "game_id": game_id,
                "series_id": series_id,
                "session": 1,
                "round_number": round_number,
                "time_s": 0.0,
                "actual_attacker_win": int(attacker == winner),
                "oof_probability": probability,
                "fold": fold,
            }
            for game_id, series_id, round_number, attacker, winner, fold, probability in (
                ("game-c9", "series-c9", 1, "c9-id", "c9-id", 0, 0.7),
                ("game-c9", "series-c9", 2, "nrg-id", "c9-id", 0, 0.4),
                ("game-sen", "series-sen", 1, "sen-id", "sen-id", 1, 0.65),
            )
        ]
    )
    plant_snapshots = pl.DataFrame(
        [
            {
                "game_id": "game-c9",
                "series_id": "series-c9",
                "session": 1,
                "round_number": 1,
                "player_id": "nrg-player",
                "team_id": "nrg-id",
                "alive": True,
                "x": 300.0,
                "y": 400.0,
            },
            {
                "game_id": "game-sen",
                "series_id": "series-sen",
                "session": 1,
                "round_number": 1,
                "player_id": "nrg-player",
                "team_id": "nrg-id",
                "alive": True,
                "x": 320.0,
                "y": 420.0,
            },
        ]
    )
    player_events = pl.DataFrame(
        schema={
            "game_id": pl.String,
            "series_id": pl.String,
            "session": pl.Int64,
            "round_number": pl.Int64,
            "transition": pl.String,
            "team_id": pl.String,
            "t_s": pl.Float64,
        }
    )
    empty = pl.DataFrame()
    return ApiDataStore(
        series=series,
        games=games,
        rounds=rounds,
        kills=kills,
        plant_snapshots=plant_snapshots,
        player_events=player_events,
        economy=empty,
        pre_round_oof=pre_round_oof,
        in_round_oof=in_round_oof,
    )


def _store_from_processed() -> ApiDataStore:
    store = load_data_store(PROCESSED_DATA_DIR)
    if not store.processed_inputs_loaded:
        pytest.skip(f"run ingest first; missing inputs: {', '.join(store.missing_inputs)}")
    if not store.oof_artifacts_loaded:
        pytest.skip(f"run models first; missing OOF artifacts: {', '.join(store.missing_inputs)}")
    return store


def test_injected_store_serves_health_teams_and_series_without_disk_reads(monkeypatch):
    api_app = importlib.import_module("counterplay.api.app")

    def fail_if_loaded():
        raise AssertionError("injected store must bypass processed-data reads")

    monkeypatch.setattr(api_app, "load_data_store", fail_if_loaded)
    with TestClient(create_app(_synthetic_store())) as client:
        health_response = client.get("/health")
        teams_response = client.get("/teams")
        all_series_response = client.get("/series")
        filtered_series_response = client.get("/series", params={"team": "Cloud9"})

    assert health_response.status_code == 200
    assert health_response.json() == {
        "status": "ready",
        "ready": True,
        "processed_inputs_loaded": True,
        "oof_artifacts_loaded": True,
        "missing_inputs": [],
        "load_errors": {},
    }
    assert {
        team.name for team in TeamsResponse.model_validate(teams_response.json()).teams
    } == {
        "Cloud9",
        "NRG",
        "Sentinels",
    }
    assert len(SeriesResponse.model_validate(all_series_response.json()).series) == 2
    filtered = SeriesResponse.model_validate(filtered_series_response.json()).series
    assert len(filtered) == 1
    assert filtered[0].series_id == "series-c9"
    assert filtered[0].opponent == "NRG"
    assert filtered[0].maps == ["Lotus"]


def test_unknown_team_and_invalid_series_query_use_stable_errors():
    with TestClient(create_app(_synthetic_store())) as client:
        unknown = client.get("/series", params={"team": "Unknown"})
        invalid = client.get("/series", params={"team": ""})

    assert unknown.status_code == 404
    assert unknown.json()["code"] == "unknown_team"
    assert set(unknown.json()) == {"code", "detail"}
    assert invalid.status_code == 422
    assert invalid.json()["code"] == "validation_error"
    assert set(invalid.json()) == {"code", "detail"}


def test_cached_map_metadata_and_image_are_served_from_the_guarded_cache():
    with TestClient(create_app(_synthetic_store())) as client:
        metadata = client.get("/maps/ascent")
        image = client.get("/maps/Ascent/image")
        unknown = client.get("/maps/Unknown")
        traversal = client.get("/maps/%2E%2E%2FREADME.md/image")

    parsed = MapResponse.model_validate(metadata.json())
    assert metadata.status_code == 200
    assert parsed.map_name == "Ascent"
    assert parsed.transform.axes_swapped is True
    assert parsed.width > 0 and parsed.height > 0
    assert parsed.site_regions
    assert parsed.image_url == "/maps/Ascent/image"
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    assert "content-disposition" not in image.headers
    assert image.content.startswith(b"\x89PNG\r\n\x1a\n")
    assert unknown.status_code == 404
    assert unknown.json()["code"] == "unknown_map"
    assert traversal.status_code == 404
    assert traversal.headers["content-type"].startswith("application/json")
    assert set(traversal.json()) == {"code", "detail"}


def test_health_stays_available_and_data_routes_fail_closed_when_files_are_missing(
    monkeypatch, tmp_path
):
    api_app = importlib.import_module("counterplay.api.app")
    monkeypatch.setattr(
        api_app,
        "load_data_store",
        lambda: load_data_store(tmp_path),
    )
    with TestClient(create_app()) as client:
        health = client.get("/health")
        response = client.get("/teams")

    assert health.status_code == 200
    assert health.json()["status"] == "not_ready"
    assert health.json()["processed_inputs_loaded"] is False
    assert health.json()["oof_artifacts_loaded"] is False
    assert response.status_code == 503
    assert response.json()["code"] == "data_unavailable"
    assert set(response.json()) == {"code", "detail"}


def test_health_exposes_unreadable_parquet_diagnostics(tmp_path):
    corrupt_file = tmp_path / "series.parquet"
    corrupt_file.write_text("not a parquet file", encoding="utf-8")
    store = load_data_store(tmp_path)

    with TestClient(create_app(store)) as client:
        health = client.get("/health")

    assert health.status_code == 200
    assert health.json()["status"] == "not_ready"
    assert health.json()["missing_inputs"]
    assert health.json()["load_errors"] == {
        "series.parquet": store.load_errors["series.parquet"]
    }


def test_data_store_uses_configured_processed_data_directory(monkeypatch, tmp_path):
    (tmp_path / "series.parquet").write_text("not a parquet file", encoding="utf-8")
    monkeypatch.setenv("COUNTERPLAY_DATA_DIR", str(tmp_path))

    store = load_data_store()

    assert "series.parquet" in store.load_errors
    assert "games.parquet" in store.missing_inputs


def test_relative_configured_data_directory_resolves_from_project_root(
    monkeypatch, tmp_path
):
    store_module = importlib.import_module("counterplay.api.store")
    processed_dir = tmp_path / "private-volume" / "processed"
    processed_dir.mkdir(parents=True)
    (processed_dir / "series.parquet").write_text(
        "not a parquet file", encoding="utf-8"
    )
    monkeypatch.setattr(store_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("COUNTERPLAY_DATA_DIR", "private-volume/processed")

    store = store_module.load_data_store()

    assert "series.parquet" in store.load_errors
    assert "games.parquet" in store.missing_inputs


def test_health_distinguishes_loaded_inputs_from_missing_oof_artifacts():
    store = _synthetic_store()
    store.pre_round_oof = None
    with TestClient(create_app(store)) as client:
        health = client.get("/health")
        response = client.get("/series")

    assert health.json()["processed_inputs_loaded"] is True
    assert health.json()["oof_artifacts_loaded"] is False
    assert health.json()["missing_inputs"] == ["models/pre_round_oof.parquet"]
    assert health.json()["load_errors"] == {}
    assert response.status_code == 503


def test_cors_uses_configured_origins_without_wildcard_credentials(monkeypatch):
    monkeypatch.setenv(
        "COUNTERPLAY_CORS_ORIGINS", "https://coach.example, https://other.example"
    )
    with TestClient(create_app(_synthetic_store())) as client:
        response = client.options(
            "/health",
            headers={
                "Origin": "https://coach.example",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://coach.example"


def test_cors_wildcard_never_enables_credentials(monkeypatch):
    monkeypatch.setenv("COUNTERPLAY_CORS_ORIGINS", "*")
    with TestClient(create_app(_synthetic_store())) as client:
        response = client.options(
            "/health",
            headers={
                "Origin": "https://coach.example",
                "Access-Control-Request-Method": "GET",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "*"
    assert response.headers.get("access-control-allow-credentials") != "true"


def test_request_schemas_accept_valid_plans_and_reject_invalid_windows():
    stress = StressTestRequest.model_validate(
        {
            "map_name": "Lotus",
            "team": "Cloud9",
            "opponent": "NRG",
            "planned_side": "attack",
            "site": "B",
            "plant_time_window": [40, 65],
            "markers": [{"kind": "route", "x": 12.5, "y": 20}],
        }
    )
    adherence = AdherenceRequest.model_validate(
        {
            "team": "Cloud9",
            "plan": {"target_site": "B", "plant_time_window": [40, 65]},
            "series_id": "2843069",
        }
    )
    assert stress.plant_time_window == (40, 65)
    assert stress.markers[0].kind == "route"
    assert adherence.plan.max_early_deaths == 1
    with pytest.raises(ValidationError):
        StressTestRequest.model_validate(
            {
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
                "plant_time_window": [65, 40],
            }
        )
    with pytest.raises(ValidationError):
        StressTestRequest.model_validate(
            {
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
                "plant_time_window": [float("nan"), 65],
            }
        )


def test_default_lifespan_loads_data_once(monkeypatch):
    api_app = importlib.import_module("counterplay.api.app")
    store = _synthetic_store()
    calls = []

    def load_once():
        calls.append(True)
        return store

    monkeypatch.setattr(api_app, "load_data_store", load_once)
    with TestClient(create_app()) as client:
        client.get("/health")
        client.get("/teams")
        client.get("/series")

    assert calls == [True]


def test_unmatched_route_uses_stable_error_body():
    with TestClient(create_app(_synthetic_store())) as client:
        response = client.get("/no-such-route")

    assert response.status_code == 404
    assert response.json()["code"] == "not_found"
    assert set(response.json()) == {"code", "detail"}


def test_openapi_declares_typed_error_models_and_png_image_content():
    with TestClient(create_app(_synthetic_store())) as client:
        document = client.get("/openapi.json").json()

    stress_responses = document["paths"]["/plan/stress-test"]["post"]["responses"]
    assert stress_responses["422"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ErrorResponse"
    )
    image_responses = document["paths"]["/maps/{name}/image"]["get"]["responses"]
    assert "image/png" in image_responses["200"]["content"]
    schemas = document["components"]["schemas"]
    for model_name in (
        "BreakdownResponse",
        "StressTestResponse",
        "AdherenceResponse",
    ):
        assert any(
            item.get("type") == "string"
            for item in schemas[model_name]["properties"]["notes"]["anyOf"]
        )


def test_synthetic_analytics_endpoints_delegate_to_typed_services(monkeypatch):
    monkeypatch.delenv("COUNTERPLAY_LLM_API_KEY", raising=False)
    store = _synthetic_store()
    stress_body = {
        "map_name": "Lotus",
        "team": "Sentinels",
        "opponent": "NRG",
        "planned_side": "attack",
        "site": "B",
        "plant_time_window": [40, 65],
        "selected_series_id": "series-sen",
        "markers": [{"kind": "route", "x": 14, "y": 20, "label": "entry"}],
    }
    adherence_body = {
        "team": "Cloud9",
        "plan": {"target_site": "B", "plant_time_window": [40, 65]},
        "series_id": "series-c9",
    }
    with TestClient(create_app(store)) as client:
        breakdown = client.get(
            "/series/series-c9/breakdown", params={"team": "Cloud9"}
        )
        stress = client.post("/plan/stress-test", json=stress_body)
        adherence = client.post("/plan/adherence", json=adherence_body)

    parsed_breakdown = BreakdownResponse.model_validate(breakdown.json())
    parsed_stress = StressTestResponse.model_validate(stress.json())
    parsed_adherence = AdherenceResponse.model_validate(adherence.json())
    assert parsed_breakdown.team_id == "c9-id"
    assert parsed_breakdown.actual_rounds == 2
    assert parsed_stress.n == 1
    assert parsed_stress.low_sample is True
    assert parsed_stress.fallback.source == "league_baseline"
    assert parsed_stress.metadata.markers_filter_rounds is False
    assert parsed_stress.markers[0].label == "entry"
    assert parsed_stress.matched_rounds[0].series_id == "series-c9"
    assert parsed_stress.defender_positions[0].alive is True
    assert parsed_stress.kill_locations
    assert parsed_adherence.team_ids == ["c9-id"]
    assert parsed_adherence.rounds_scored == 2
    assert len(parsed_adherence.rules) == 7
    assert "notes" not in breakdown.json()
    assert "notes" not in stress.json()
    assert "notes" not in adherence.json()


def test_analytics_endpoints_include_generated_notes(monkeypatch):
    api_routes = importlib.import_module("counterplay.api.routes")
    monkeypatch.setattr(
        api_routes, "generate_optional_notes", lambda _: "Review the computed pattern."
    )
    with TestClient(create_app(_synthetic_store())) as client:
        breakdown = client.get(
            "/series/series-c9/breakdown", params={"team": "Cloud9"}
        )
        stress = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
                "plant_time_window": [40, 65],
            },
        )
        adherence = client.post(
            "/plan/adherence",
            json={
                "team": "Cloud9",
                "plan": {"target_site": "B", "plant_time_window": [40, 65]},
                "series_id": "series-c9",
            },
        )

    assert breakdown.json()["notes"] == "Review the computed pattern."
    assert stress.json()["notes"] == "Review the computed pattern."
    assert adherence.json()["notes"] == "Review the computed pattern."


def test_analytics_routes_return_stable_404_400_422_and_503_errors():
    store = _synthetic_store()
    with TestClient(create_app(store)) as client:
        unknown_series = client.get(
            "/series/missing/breakdown", params={"team": "Cloud9"}
        )
        wrong_series_team = client.get(
            "/series/series-c9/breakdown", params={"team": "Sentinels"}
        )
        unknown_team = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Lotus",
                "team": "unknown",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
            },
        )
        unknown_map = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Unknown map",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
            },
        )
        unknown_site = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "Unknown site",
            },
        )
        same_team = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "Cloud9",
                "planned_side": "attack",
                "site": "B",
            },
        )
        invalid_window = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
                "plant_time_window": [65, 40],
            },
        )
        bad_series = client.post(
            "/plan/adherence",
            json={
                "team": "Cloud9",
                "series_id": "missing",
                "plan": {"target_site": "B", "plant_time_window": [40, 65]},
            },
        )

    assert unknown_series.status_code == 404
    assert unknown_series.json()["code"] == "unknown_series"
    assert wrong_series_team.status_code == 400
    assert wrong_series_team.json()["code"] == "team_not_in_series"
    assert unknown_team.status_code == 404
    assert unknown_team.json()["code"] == "unknown_team"
    assert unknown_map.status_code == 404
    assert unknown_map.json()["code"] == "unknown_map_or_site"
    assert unknown_site.status_code == 404
    assert unknown_site.json()["code"] == "unknown_map_or_site"
    assert same_team.status_code == 400
    assert same_team.json()["code"] == "invalid_team_selection"
    assert invalid_window.status_code == 422
    assert invalid_window.json()["code"] == "validation_error"
    assert bad_series.status_code == 404
    assert bad_series.json()["code"] == "unknown_series"
    for response in (
        unknown_series,
        wrong_series_team,
        unknown_team,
        unknown_map,
        unknown_site,
        same_team,
        invalid_window,
        bad_series,
    ):
        assert set(response.json()) == {"code", "detail"}


def test_analytics_routes_return_503_when_store_is_not_ready(monkeypatch, tmp_path):
    api_app = importlib.import_module("counterplay.api.app")
    monkeypatch.setattr(api_app, "load_data_store", lambda: load_data_store(tmp_path))
    with TestClient(create_app()) as client:
        breakdown = client.get("/series/series-c9/breakdown", params={"team": "Cloud9"})
        stress = client.post(
            "/plan/stress-test",
            json={
                "map_name": "Lotus",
                "team": "Cloud9",
                "opponent": "NRG",
                "planned_side": "attack",
                "site": "B",
            },
        )
        adherence = client.post(
            "/plan/adherence",
            json={
                "team": "Cloud9",
                "plan": {"target_site": "B", "plant_time_window": [40, 65]},
            },
        )

    assert all(
        response.status_code == 503
        and response.json()["code"] == "data_unavailable"
        and set(response.json()) == {"code", "detail"}
        for response in (breakdown, stress, adherence)
    )


@pytest.mark.requires_data
def test_api_cloud9_demo_routes_and_warm_response_targets(monkeypatch):
    monkeypatch.delenv("COUNTERPLAY_LLM_API_KEY", raising=False)
    store = _store_from_processed()
    stress_body = {
        "map_name": "Lotus",
        "team": "Cloud9",
        "opponent": "NRG",
        "planned_side": "attack",
        "site": "B",
        "plant_time_window": [40, 65],
        "selected_series_id": "2843069",
        "markers": [{"kind": "route", "x": 100, "y": 200, "label": "entry"}],
    }
    with TestClient(create_app(store)) as client:
        first_breakdown = client.get(
            "/series/2843069/breakdown", params={"team": "Cloud9"}
        )
        started = time.perf_counter()
        warm_breakdown = client.get(
            "/series/2843069/breakdown", params={"team": "Cloud9"}
        )
        breakdown_seconds = time.perf_counter() - started

        first_stress = client.post("/plan/stress-test", json=stress_body)
        started = time.perf_counter()
        warm_stress = client.post("/plan/stress-test", json=stress_body)
        stress_seconds = time.perf_counter() - started

    assert first_breakdown.status_code == 200, first_breakdown.text
    assert first_stress.status_code == 200, first_stress.text
    parsed_breakdown = BreakdownResponse.model_validate(warm_breakdown.json())
    parsed_stress = StressTestResponse.model_validate(warm_stress.json())
    assert parsed_breakdown.series_id == "2843069"
    assert parsed_breakdown.team_name == "Cloud9"
    assert parsed_breakdown.actual_rounds == 25
    assert parsed_stress.metadata.markers_filter_rounds is False
    assert parsed_stress.markers[0].label == "entry"
    assert breakdown_seconds < 1.5
    assert stress_seconds < 1.5
    print(
        f"Warm API timing: breakdown={breakdown_seconds:.4f}s, "
        f"stress-test={stress_seconds:.4f}s"
    )


@pytest.mark.requires_data
def test_api_sentinels_generality_across_all_team_routes(monkeypatch):
    monkeypatch.delenv("COUNTERPLAY_LLM_API_KEY", raising=False)
    store = _store_from_processed()
    valid_series = store.games.filter(
        pl.col("session_valid")
        & (
            (pl.col("team_a_name").str.to_lowercase() == "sentinels")
            | (pl.col("team_b_name").str.to_lowercase() == "sentinels")
        )
    ).sort(["series_id", "game_number"])
    supported_map_keys = {name.casefold() for name in supported_maps()}
    selected_game = next(
        (
            row
            for row in valid_series.to_dicts()
            if isinstance(row.get("map"), str)
            and row["map"].casefold() in supported_map_keys
            and store.rounds.filter(
                (pl.col("series_id") == row["series_id"])
                & pl.col("winner").is_not_null()
            ).height
        ),
        None,
    )
    assert selected_game is not None, "no valid Sentinels series with scored rounds"
    series_id = str(selected_game["series_id"])
    map_name = selected_game["map"]
    opponent = (
        selected_game["team_b_name"]
        if selected_game["team_a_name"].casefold() == "sentinels"
        else selected_game["team_a_name"]
    )
    site = site_regions(map_name)[0].site
    with TestClient(create_app(store)) as client:
        series_response = client.get("/series", params={"team": "Sentinels"})
        breakdown = client.get(
            f"/series/{series_id}/breakdown", params={"team": "Sentinels"}
        )
        stress = client.post(
            "/plan/stress-test",
            json={
                "map_name": map_name,
                "team": "Sentinels",
                "opponent": opponent,
                "planned_side": "attack",
                "site": site,
            },
        )
        adherence = client.post(
            "/plan/adherence",
            json={
                "team": "Sentinels",
                "series_id": series_id,
                "map_name": map_name,
                "plan": {"target_site": site, "plant_time_window": [40, 65]},
            },
        )

    assert series_response.status_code == 200, series_response.text
    assert any(
        item["series_id"] == series_id for item in series_response.json()["series"]
    )
    assert breakdown.status_code == 200, breakdown.text
    assert BreakdownResponse.model_validate(breakdown.json()).team_name == "Sentinels"
    assert stress.status_code == 200, stress.text
    assert isinstance(StressTestResponse.model_validate(stress.json()).n, int)
    assert adherence.status_code == 200, adherence.text
    parsed_adherence = AdherenceResponse.model_validate(adherence.json())
    assert parsed_adherence.rounds_scored > 0
    assert parsed_adherence.team_ids
    assert all(
        item.team_id in parsed_adherence.team_ids
        for rule in parsed_adherence.rules
        for item in rule.round_results
    )