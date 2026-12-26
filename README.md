---
title: Counterplay
emoji: 🎯
colorFrom: blue
colorTo: purple
sdk: docker
app_port: 7860
pinned: false
---

# Counterplay

Counterplay is a VALORANT tactical-scouting workbench for coaches. It closes the loop from **why a series was lost → whether a plan is supported by history → whether the team executed it**. It was built for the Cloud9 x JetBrains “Sky’s The Limit” 2026 hackathon.

**[🚀 Live Demo](https://counterplayy.vercel.app)** · **[🤖 AI Workflow Showcase](./AI_SHOWCASE.md)** · **Demo Video (YouTube):** `https://www.youtube.com/watch?v=na7_QIqvP00`

## The problem

Coaches need to connect the reason a team lost with an evidence-backed adjustment, test that plan against comparable opponent history, and then check whether the team executed it. Counterplay puts those retrospective scouting steps in one workflow without claiming to provide live-match data or observations the feed does not contain.

## The coaching loop

- **Breakdown — Why did we lose?** Compare actual and model-expected rounds by map, review costly win-probability swings, and compare first-kill rates with the team-series distribution.
- **Stress-test — Will the fix work?** Compare a site/timing plan with historical opponent and league rounds. Results include observed win rates, two-sided 95% Wilson intervals, league baselines, sample-size context, and observed minimap positions.
- **Adherence — Did the team run the plan?** Score seven evidence-backed rules as `met`, `missed`, or `not_applicable`; inspect applicable denominators, round evidence, and observed win rates when rules were met versus missed.
- **Verified AI notes:** optionally summarize computed analytics; notes are omitted when credentials are absent or a draft contains unsupported numeric claims.

The system is retrospective only. It does not provide live-match scouting, Riot API access, VOD/YouTube ingestion, or utility landing positions. GRID positions are event-sampled; plant sites are inferred from planter-position proxies, not authoritative spike coordinates.

When present in the API's actual listings, the demo selectors default to Cloud9 and series `2843069`; otherwise they choose a valid available team/series. No match outcomes are embedded in the frontend.

## Production screenshots

#### 1. Series Breakdown — Cloud9 vs NRG, series `2843069`

![Series Breakdown showing Cloud9's actual and expected rounds](docs/screenshots/01-breakdown.png)

#### 2. Plan Stress-Test — Cloud9 attacking Lotus B against NRG

![Plan Stress-Test with the observed historical sample and minimap](docs/screenshots/02-stress-test.png)

#### 3. Adherence — Did the team run the plan? Cloud9, series `2843069`, Lotus B

![Adherence Scorecard with the computed rules and evidence panels collapsed](docs/screenshots/03-adherence.png)

## Repository layout

- `backend/` — FastAPI, GRID ingestion, models, stats services, and tests.
- `frontend/` — React, TypeScript, Vite, minimap UI, and end-to-end tests.
- `data/maps/` — committed public map metadata, site geometry, and minimaps.
- `docs/` — data contract, API, methodology, and build/review history.
- `scripts/` — explicit map-cache and region-fit workflows plus data safeguards.

## Data and license

**Data licence note:** Raw GRID match data is excluded from Git and must be obtained and used only under the official hackathon-only licence/terms. Processed Parquet tables and OOF prediction files are also excluded from Git and are held in a private Hugging Face Dataset for runtime use; they are not redistributed with this repository. The repository's MIT `LICENSE` covers this project's code and does not grant rights to GRID data. Public Valorant map metadata and minimaps are cached under `data/maps/` for offline use.

For local data work, clone the GRID starter repository beside this repository, read its README and follow its license before processing:

```sh
cd ..
git clone --filter=blob:none --sparse https://github.com/cloud9esports/stl-hackathon-2026-grid-starter.git
cd stl-hackathon-2026-grid-starter
git sparse-checkout set val val-ability-supplements meta
```

The ingest reads `STL_DATA_DIR` (default `../stl-hackathon-2026-grid-starter`) and streams compressed files. From the Counterplay root, build local processed tables and out-of-fold predictions:

```sh
uv sync --project backend
STL_DATA_DIR=../stl-hackathon-2026-grid-starter uv run --project backend python -m counterplay.ingest.run
uv run --project backend python -m counterplay.models.pre_round
uv run --project backend python -m counterplay.models.in_round
```

This creates `data/processed/` and `data/processed/models/` locally; both are git-ignored and must remain outside source-control and deployment images.

## Run locally

Requirements: Python 3.11+ with `uv`, Node.js 22+, and npm. The API remains available without processed data (`/health` reports not-ready and analytics routes return 503); the complete app needs the processed inputs and both OOF files described in [Deployment](#deployment).

From the repository root:

```sh
uv sync --project backend
COUNTERPLAY_DATA_DIR=data/processed uv run --project backend uvicorn counterplay.api.app:app --reload
```

In another terminal:

```sh
cd frontend
npm ci
cp .env.example .env.local
npm run dev
```

The Vite app is served at `http://localhost:5173`, the API at `http://localhost:8000`, and the OpenAPI UI at `http://localhost:8000/docs`. Run the requested checks from the repository root:

```sh
(cd backend && uv run pytest -q)
(cd frontend && npm test)
(cd frontend && npm run build)
```

Frontend lint is available as `(cd frontend && npm run lint)`. The Playwright flows exercise the API started by their config and require processed data and an installed browser (`npx playwright install chromium`, then `npm run test:e2e`). If default ports are occupied, set `COUNTERPLAY_E2E_API_PORT` and `COUNTERPLAY_E2E_WEB_PORT` (for example, `COUNTERPLAY_E2E_API_PORT=8001 COUNTERPLAY_E2E_WEB_PORT=5174 npm run test:e2e`). Without processed tables, `requires_data` tests skip with the reason `run ingest first`; synthetic and unit tests still run.

## Methodology

- **Expected rounds:** Pre-round win probabilities are out-of-fold predictions from five-fold `GroupKFold` splits by game, never in-sample predictions. One attacker-perspective probability and its complement are used for both teams; the in-round model applies monotonic constraints to alive-player counts and uses only evidence observed by each prediction time.
- **Stress-Test:** Reports a two-sided 95% Wilson interval and a league baseline under the same map/side/site/timing criteria. When a series cutoff is selected, candidate games must start strictly before its earliest valid game; only before-outcome plants count. Coordinates are observed event/snapshot positions, not interpolated paths or utility landing points.
- **Adherence:** Scores seven evidence-backed rules—target site/timing, plant before outcome, opening duel, early survival, trade discipline, post-plant conversion, and plant-time man advantage—as `met`, `missed`, or `not_applicable`. Applicability denominators are explicit; missing evidence is not treated as success.
- **AI notes:** Optional notes are verified against computed response statistics; unsupported numeric claims are retried and then removed. Without credentials, notes are omitted and analytics still work.

Map geometry, model evaluation details (including the documented Ascent containment exception), matching semantics, and rule applicability are described in [the methodology](docs/methodology.md), [data-format notes](docs/data-format.md), and [API contract](docs/api.md).

## Architecture

- **Data pipeline:** `zstandard` streams compressed GRID events into local Parquet tables; DuckDB is included in the backend's declared data dependencies.
- **Frontend:** React + TypeScript + Vite, deployed from `frontend/` on Vercel.
- **API:** FastAPI with a lifespan-loaded shared data store in a portable Docker image, deployed on Railway.
- **Plan statistics:** Stress-Test uses two-sided 95% Wilson confidence intervals and same-criteria league baselines; Adherence retains `met` / `missed` / `not_applicable` states and explicit denominators.
- **Visual stack:** Konva renders minimap overlays and Recharts renders analytics charts.
- **Private artifacts:** A private Hugging Face Dataset (`Goutam261/counterplay-processed`) supplies the seven processed tables and two OOF prediction files at runtime; a Railway persistent volume caches them between restarts. GRID and derived artifacts are not in Git or the container image.
- **Map assets:** Public map metadata, site regions, and minimaps are committed locally and served offline by the API.

## JetBrains workflow

JetBrains Air hosted the supervised, phase-by-phase build and independent-review workflow. Junie (`gpt-6-luna`) implemented and tested approved checkpoints, maintained the plan and build log, and performed self-reviews; Claude Opus 5.5 was used for independent review at designated checkpoints. PyCharm was the project IDE for editing and running the Python backend, frontend, tests, and local deployment workflows. The decision history, accepted findings, measurements, and limitations are recorded in [`docs/build-log.md`](docs/build-log.md).

## Deployment

### Frontend on Vercel

The production frontend is [https://counterplayy.vercel.app](https://counterplayy.vercel.app), built from the `frontend/` root with Vite and the SPA rewrite in `frontend/vercel.json`. `VITE_API_BASE_URL` is set at build time to the production API origin. For a separate Vercel project, use `frontend/` as its root directory, `npm run build` as the build command, and `dist` as the output directory.

### Backend on Railway

The production FastAPI service is [https://api-production-7ee8c765.up.railway.app](https://api-production-7ee8c765.up.railway.app). It runs the root Dockerfile as a non-root user, uses a persistent volume mounted at `/app/data/processed`, and loads the tables and OOF predictions once at startup. `COUNTERPLAY_CORS_ORIGINS` is configured with the exact production Vercel origin.

The nine runtime artifacts are held in the private Hugging Face Dataset `Goutam261/counterplay-processed`: seven API tables plus `models/pre_round_oof.parquet` and `models/in_round_oof.parquet`. Railway sets `COUNTERPLAY_HF_DATASET_REPO` and a read-only `HF_TOKEN` secret. The startup bootstrap downloads missing files to `COUNTERPLAY_DATA_DIR` (default `/app/data/processed`); the persistent volume prevents repeated downloads after the first successful bootstrap. Never place the token in source, the README, or Git.

To provision or refresh a private Dataset from a local processed ingest, authenticate with Hugging Face outside the repository files and run:

```sh
uv sync --project backend
COUNTERPLAY_HF_DATASET_REPO=YOUR_ACCOUNT/counterplay-processed \
  uv run --project backend python scripts/upload_processed_hf.py
```

The uploader validates the seven tables and two OOF files, refuses a public Dataset, and uploads only that explicit allowlist. For another Docker host, mount the private artifacts at `/app/data/processed` (or set `COUNTERPLAY_DATA_DIR` to the mount path) and configure CORS and secrets through the host's environment/secret settings. The Docker image excludes GRID and processed data; see `.env.example` and [the API deployment notes](docs/api.md) for configuration. Deployment provider limits and storage pricing may change, so confirm current terms before changing hosting.

### Backend Docker image

Build from the repository root so the Dockerfile can copy the backend and public map cache:

```sh
docker build -t counterplay-api .
```

For a local container, mount the private processed directory read-only at the default runtime path:

```sh
docker run --rm -p 8000:8000 \
  --mount "type=bind,source=$(pwd)/data/processed,target=/app/data/processed,readonly" \
  -e COUNTERPLAY_DATA_DIR=/app/data/processed \
  -e COUNTERPLAY_CORS_ORIGINS=http://localhost:5173 \
  counterplay-api
```

On Render, Railway, Fly.io, or another Docker host, provision a **private persistent volume** and mount it at `/app/data/processed` (or set `COUNTERPLAY_DATA_DIR` to the chosen mount path). Upload the generated artifacts to that volume using the host's private volume/SFTP/CLI mechanism, preserving this exact relative layout:

```text
series.parquet
games.parquet
rounds.parquet
kills.parquet
plant_snapshots.parquet
player_events.parquet
economy.parquet
models/pre_round_oof.parquet
models/in_round_oof.parquet
```

For shell-accessible hosts, an archive suitable for secure upload can be prepared outside the repository:

```sh
mkdir -p /secure-upload-path
tar -C data/processed -czf /secure-upload-path/counterplay-processed.tgz \
  series.parquet games.parquet rounds.parquet kills.parquet \
  plant_snapshots.parquet player_events.parquet economy.parquet \
  models/pre_round_oof.parquet models/in_round_oof.parquet
```

For a host with SSH/SFTP access, transfer and extract it into the private volume's host path (replace both placeholders with the host's actual values):

```sh
scp /secure-upload-path/counterplay-processed.tgz deploy@BACKEND_HOST:/tmp/
ssh deploy@BACKEND_HOST 'mkdir -p /path/to/private-volume && tar -xzf /tmp/counterplay-processed.tgz -C /path/to/private-volume && rm /tmp/counterplay-processed.tgz'
```

For managed hosts without shell access, use their private volume upload/CLI mechanism to place the same files at the same relative paths. Mount the host volume into the container at `/app/data/processed` or set `COUNTERPLAY_DATA_DIR` to another in-container mount path. Ensure the container's non-root user can read the files. Configure `COUNTERPLAY_CORS_ORIGINS`, and optionally configure the LLM variables in `.env.example` through the host's secret/environment settings. The API loads the required Parquet and OOF files once at startup; missing or unreadable files appear in `/health` and leave analytics unavailable (503). This procedure does not enable Hugging Face downloads; those are opt-in through the Docker bootstrap settings above.

For Railway with the private Hugging Face bootstrap, attach a persistent volume to the `api` service at `/app/data/processed` and set `COUNTERPLAY_DATA_DIR=/app/data/processed`, `COUNTERPLAY_HF_DATASET_REPO`, and the read-only `HF_TOKEN` secret. Set Railway's `RAILWAY_RUN_UID=0`: the entrypoint uses root only to set the mounted directory owner, then drops to the `counterplay` user before downloading data or starting Uvicorn. The first boot downloads missing files; later restarts reuse the volume instead of fetching them again. Mount only the processed directory so the public map cache at `/app/data/maps` remains available. Railway volume storage may incur charges.

The live API health endpoint is [`/health`](https://api-production-7ee8c765.up.railway.app/health). Never put credentials or processed artifacts in Git, a Vercel build, or the Docker image.

## Roadmap

- Complete owner-approved deployment, private artifact provisioning, and a live end-to-end demo.
- Add coach feedback and further validated scouting views while retaining observed-data provenance.
- Explore scrim uploads and VOD-assisted workflows only as future work; neither is implemented or in scope for the current app.
