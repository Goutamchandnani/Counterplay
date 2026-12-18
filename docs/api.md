# Counterplay API

The API is served by FastAPI and documents its Pydantic v2 contracts at `/docs` (OpenAPI JSON: `/openapi.json`). Run locally from the repository root:

```sh
cd backend
uv run uvicorn counterplay.api.app:app --reload
```

Listing and analytics routes use the processed tables and out-of-fold predictions loaded once during the application lifespan. `create_app(store=...)` accepts an in-memory `ApiDataStore` for tests and does not read processed files. The app can start without processed data; `/health` remains available and data-dependent routes return `503` until inputs are ready. Map routes read only the committed offline map cache.

## Runtime data directory

`COUNTERPLAY_DATA_DIR` selects the directory containing processed Parquet inputs; it defaults to `data/processed` under the repository/application root. Relative values are resolved from that root, while production deployments should use an absolute path. The API reads the required files once in its lifespan. The Docker entrypoint can optionally download missing files before Uvicorn starts when `COUNTERPLAY_HF_DATASET_REPO` is configured; without that variable, local and Docker startup do not contact Hugging Face. The expected files are the seven table Parquets (`series`, `games`, `rounds`, `kills`, `plant_snapshots`, `player_events`, and `economy`) plus `models/pre_round_oof.parquet` and `models/in_round_oof.parquet`. Preserve the `models/` subdirectory. Missing or unreadable files are reported by `/health`; analytics endpoints return `503` until all required inputs are available. See the repository-root `README.md` for volume, Hugging Face, and secure-upload procedures.

For the optional private Hugging Face Dataset bootstrap, set `COUNTERPLAY_HF_DATASET_REPO` to a Dataset repo id and provide a read-authorized `HF_TOKEN` as a deployment secret. The Docker entrypoint checks for all nine required files and downloads only missing paths into `COUNTERPLAY_DATA_DIR`; if any required file is absent and `HF_TOKEN` is missing, startup fails with a clear configuration error. The uploader CLI requires all files, creates a private Dataset when absent, refuses to upload to a public repo, and allowlists only these nine Parquets. See `README.md` for setup and the one-command upload.

`COUNTERPLAY_MAPS_DIR` selects the offline public map cache, defaulting to `data/maps` under the repository/application root. Relative values are resolved from that root; the Docker image sets it explicitly to `/app/data/maps`. The cache must contain `valorant-api-maps.json`, `site-regions/`, and `minimaps/`; map requests do not fetch assets over the network.

## Readiness and errors

`GET /health` returns `200` with `ready`, `processed_inputs_loaded`, `oof_artifacts_loaded`, `missing_inputs`, and `load_errors`. `load_errors` maps each unreadable input's relative path to its loader diagnostic; it is empty when there were no read errors.

```json
{
  "status": "not_ready",
  "ready": false,
  "processed_inputs_loaded": false,
  "oof_artifacts_loaded": false,
  "missing_inputs": ["series.parquet", "models/pre_round_oof.parquet"],
  "load_errors": {"series.parquet": "unable to read parquet file"}
}
```

Processed inputs comprise `series`, `games`, `rounds`, `kills`, `plant_snapshots`, `player_events`, and `economy`; the OOF artifacts are `models/pre_round_oof.parquet` and `models/in_round_oof.parquet`. Readiness is true only when all are loaded.

Errors use the same JSON shape:

```json
{"code": "unknown_series", "detail": "Unknown series: 123"}
```

| Status | Meaning |
|---|---|
| `400` | Invalid cross-field selection, such as a team not participating in the selected breakdown series or identical stress-test team/opponent |
| `404` | Unknown team, series, map, or map site |
| `422` | Invalid request fields, non-finite or inverted time window, or malformed body |
| `503` | Required processed inputs/OOF artifacts are missing or an analytics computation cannot be completed from loaded data |

Validation errors also return `{code, detail}` with `code="validation_error"`. Missing data routes use `code="data_unavailable"`.

## Endpoints

### `GET /teams`

Response model: `TeamsResponse { teams: TeamSummary[] }`, where each `TeamSummary` is `{ team_id: string, name: string }`. IDs are unique and the name is chosen from the ingested team records.

```json
{"teams": [{"team_id": "cloud9-id", "name": "Cloud9"}]}
```

### `GET /series?team={id-or-name}`

Response model: `SeriesResponse { series: SeriesSummary[] }`; each summary is `{ series_id, date, tournament, teams, opponent, maps }`, with `teams: TeamSummary[]`, nullable `date`/`tournament`/`opponent`, and `maps: string[]`. The optional `team` filter accepts an ID or case-insensitive name. When filtered, `opponent` is the other participant's name; without a filter it is `null` because no team perspective was selected.

### `GET /series/{series_id}/breakdown?team={id-or-name}`

Response model: `BreakdownResponse` includes `series_id`, `team_id`, `team_name`, `maps: [{map, round_count, actual_rounds, expected_rounds}]`, aggregate `actual_rounds` and `expected_rounds`, `first_kill_rate`, `first_kill_rate_percentile`, `league_team_series_count`, and `costliest_rounds`. Each costliest round includes its game/map/round identity, actual outcome, pre-round probability, swing magnitude and endpoints/time, and in-round observation count. Expected rounds use only attacker-perspective pre-round OOF predictions and their complement; costliest-round changes use in-round OOF predictions. The requested team must have played in the selected series.

### `POST /plan/stress-test`

Example request:

```json
{
  "map_name": "Lotus",
  "team": "Cloud9",
  "opponent": "NRG",
  "planned_side": "attack",
  "site": "B",
  "plant_time_window": [40, 65],
  "selected_series_id": "2843069",
  "markers": [{"kind": "route", "x": 410, "y": 290, "label": "entry"}]
}
```

`planned_side` is `attack` or `defense`; the plant-time bounds are optional, finite, ordered, and inclusive. Each marker has `kind` (`route` or `utility`), numeric `x`/`y`, and an optional label. Markers are echoed for display and never filter matching rounds. GRID positions are event-sampled and utility landing spots are unavailable.

The `StressTestResponse` model contains `wins`, `n`, `win_rate`, `wilson_95_ci: {lower, upper}`, `league_baseline: {wins, n, win_rate}`, `low_sample`, optional `fallback: {source, label, win_rate, n}`, `matched_rounds`, `defender_positions`, `kill_locations`, echoed `markers`, the canonical `plan`, and `metadata`. Spatial records preserve round/player/team IDs, source and event/plant timing, game coordinates, and minimap coordinates; kill records also include side, role, and plant phase. `low_sample` is true for fewer than 8 opponent rounds; the response then includes an explicitly labelled league-baseline fallback. Both rates are conditional on a plant occurring before the round outcome. When `selected_series_id` is supplied, the selected series is excluded and the same strict per-game start-time cutoff is applied to opponent and league candidates.

### `POST /plan/adherence`

Example request:

```json
{
  "team": "Cloud9",
  "series_id": "2843069",
  "map_name": "Lotus",
  "plan": {
    "target_site": "B",
    "plant_time_window": [40, 65],
    "max_early_deaths": 1,
    "early_survival_window_s": 20,
    "trade_window_s": 3
  }
}
```

`series_id` and `map_name` are optional scopes. `AdherenceResponse` contains the requested `team`, resolved `team_ids`, `scope`, and `rounds_scored`. Its seven `rules` each include `rule_id`, label/parameters/evidence, `met_count`, `missed_count`, `not_applicable_count`, `applicable_n`, nullable `adherence_rate`, `win_rate_when_met` and `win_rate_when_missed` (`{wins, denominator, rate}`), and `round_results`. Each round result carries game/session/round/series identity, map, team ID, team outcome, status, reason, and evidence for drill-down.

## Optional verified AI notes

Breakdown, stress-test, and adherence responses may include a `notes` string. The API sends only the computed response statistics to an OpenAI-compatible chat-completions endpoint; the prompt prohibits adding facts not present in that JSON. If no API key is configured, or the provider fails, times out, or cannot produce a fully verified note, the analytics response still succeeds and omits `notes`.

Configure the provider with these environment variables:

| Variable | Required | Default / behavior |
|---|---|---|
| `COUNTERPLAY_LLM_API_KEY` | Yes, to enable notes | Unset or blank disables note generation and all provider calls. |
| `COUNTERPLAY_LLM_BASE_URL` | No | `https://api.openai.com/v1`; set this to the OpenAI-compatible API root. The API appends `/chat/completions`. |
| `COUNTERPLAY_LLM_MODEL` | No | `gpt-4o-mini`. |
| `COUNTERPLAY_LLM_TIMEOUT_SECONDS` | No | `4.0` seconds per provider request; values above `4.0` are capped at `4.0`. Invalid/non-positive values use the default. |

Digit-form numeric tokens and common spelled-out cardinal numbers are checked against numeric values in that response's computed statistics. Only finite JSON numeric values are evidence: fields named `id` or ending in `_id`, and all string values (including IDs and ISO timestamps), are excluded. The prompt also instructs the provider not to cite raw internal IDs or timestamps.

For a digit-form claim, let `d` be the number of digits after the decimal point in its mantissa and `e` its scientific-notation exponent (`0` when absent). It is supported only when the absolute difference from a numeric statistic is at most `0.5 × 10^(e − d) + 1e-12`; the boundary is inclusive and the tiny epsilon handles decimal comparison. Thus integer claims use a half-unit tolerance (`6.7` supports `7`, but not `9`), while `1.2e3` uses a tolerance of `50`. Spelled-out cardinal claims must exactly match an integer statistic. Percent claims use the same displayed-precision tolerance in percentage points and may match ratio-like fields scaled by 100: for example, `0.6078` supports `60.8%` or `61%`, but not `62%`. If a draft contains unsupported numbers, it is retried at most twice after the initial draft; after the final attempt, sentences containing unsupported numbers are removed. A provider timeout/failure is not retried and immediately degrades to omitted notes. Provider requests default to 4 seconds and are capped at 4 seconds; the no-key path does not make a provider request.

### `GET /maps/{name}` and `GET /maps/{name}/image`

The metadata response model is `{map_name, uuid, transform, site_regions, width, height, image_url}`. `transform` contains the four cached API coefficients plus `axes_swapped`; each site region contains its name, circle center/radius, and callout anchor. The image route returns the committed PNG cache as `image/png`. Both routes are offline; image paths are resolved only through `counterplay.maps.minimap_path`, which rejects paths outside the configured map-cache directory.

## CORS

Set `COUNTERPLAY_CORS_ORIGINS` to a comma-separated origin list. The default is `http://localhost:5173`. Wildcard origins disable credential support; the API does not combine `*` with credentialed CORS.