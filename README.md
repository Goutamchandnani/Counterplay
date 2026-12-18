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

**Live demo:** _Not deployed yet — URL to be added after owner-approved deployment._

## Product

- **Series Breakdown:** compare actual and model-expected rounds by map, review costly win-probability swings, and compare first-kill rates with the team-series distribution.
- **Plan Stress-Test:** compare a site/timing plan with historical opponent and league rounds, including a Wilson confidence interval, sample-size warning, and observed minimap positions.
- **Adherence Scorecard:** score seven evidence-backed tactical rules as met, missed, or not applicable, with denominators and round-level evidence.
- **Verified AI notes:** optionally summarize computed analytics; notes are omitted when credentials are absent or a draft contains unsupported numeric claims.

The system is retrospective only. It does not provide live-match scouting, Riot API access, VOD/YouTube ingestion, or utility landing positions. GRID positions are event-sampled; plant sites are inferred from planter-position proxies, not authoritative spike coordinates.

When present in the API's actual listings, the demo selectors default to Cloud9 and series `2843069`; otherwise they choose a valid available team/series. No match outcomes are embedded in the frontend.

## Repository layout

- `backend/` — FastAPI, GRID ingestion, models, stats services, and tests.
- `frontend/` — React, TypeScript, Vite, minimap UI, and end-to-end tests.
- `data/maps/` — committed public map metadata, site geometry, and minimaps.
- `docs/` — data contract, API, methodology, and build/review history.
- `scripts/` — explicit map-cache and region-fit workflows plus data safeguards.

## Data and license

GRID match data is **not included**. It is governed by the official hackathon-only license/terms and must be obtained and used only as authorized. Do not commit or redistribute GRID source, processed Parquet, or model prediction files. The repository's MIT `LICENSE` covers this project's code; it does not grant rights to GRID data. Public Valorant map metadata and minimaps are cached under `data/maps/` for offline use.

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

The Vite app is served at `http://localhost:5173`, the API at `http://localhost:8000`, and the OpenAPI UI at `http://localhost:8000/docs`. Run backend tests from `backend/` with `uv run pytest -q -s`; run frontend checks from `frontend/` with `npm test`, `npm run lint`, and `npm run build`. The Playwright flows exercise the API started by their config and require processed data and an installed browser (`npx playwright install chromium`, then `npm run test:e2e`). If default ports are occupied, set `COUNTERPLAY_E2E_API_PORT` and `COUNTERPLAY_E2E_WEB_PORT` (for example, `COUNTERPLAY_E2E_API_PORT=8001 COUNTERPLAY_E2E_WEB_PORT=5174 npm run test:e2e`). Without processed tables, `requires_data` tests skip with the reason `run ingest first`; synthetic and unit tests still run.

## Methodology

Map transforms and site regions use the committed offline Valorant API cache; inferred labels, their limits, and the Ascent containment exception are documented in [the methodology](docs/methodology.md). Expected rounds use game-grouped out-of-fold model predictions. Stress-test statistics use a same-criteria historical league baseline and Wilson intervals with a strict selected-series cutoff. Adherence rules preserve three-state applicability and expose their evidence. See [the data-format notes](docs/data-format.md) and [API contract](docs/api.md) for precise definitions.

## JetBrains workflow

JetBrains Air hosted the supervised, phase-by-phase build and independent review workflow. Junie (`gpt-6-luna`) implemented and tested checkpoints, maintained the plan and build log, and performed self-reviews; Claude Opus 5.5 was used for independent review at designated checkpoints. The decision history, accepted findings, measurements, and limitations are recorded in [`docs/build-log.md`](docs/build-log.md).

## Deployment

### Frontend on Vercel

Create a Vercel project using its free Hobby tier where eligible, with **Root Directory** `frontend/`, framework preset Vite, build command `npm run build`, and output directory `dist`. `frontend/vercel.json` supplies the SPA fallback rewrite. Set `VITE_API_BASE_URL` in the Vercel project's environment variables to the deployed backend origin (no trailing slash); Vite embeds this value at build time. Set the backend's `COUNTERPLAY_CORS_ORIGINS` to the exact Vercel production origin (and any approved preview origins).

### Backend on Hugging Face Spaces

The repository README metadata selects the Docker SDK and `app_port: 7860`. Create a Docker Space on the free CPU tier where available, then publish this repository's root Docker build context to the Space (including `Dockerfile`, `backend/`, and `data/maps/`; do not include `data/processed/`). Set the Space variable `PORT=7860` to match `app_port`. The Docker command honors this variable and defaults to port `8000` for local containers and other hosts. The container remains non-root; `/app/data/processed` and the Hugging Face cache are writable by its runtime user.

Keep the processed artifacts in a **private Hugging Face Dataset**, separate from the Space repository:

1. Create a private Dataset repo, for example `YOUR_ACCOUNT/counterplay-processed`.
2. On the machine with the local ingest output, authenticate with `hf auth login` (or set `HF_TOKEN` in the shell to a write-enabled token), then upload the nine API-required Parquet files in one command:

   ```sh
   uv sync --project backend
   COUNTERPLAY_HF_DATASET_REPO=YOUR_ACCOUNT/counterplay-processed \
     uv run --project backend python scripts/upload_processed_hf.py
   ```

   The command requires all seven table files and both `models/` OOF files, creates a private Dataset if needed, refuses an existing public Dataset, and uploads only those required files. The repository code, GRID source, unrelated local files, and HF credentials are not uploaded. The upload is approximately the size of the local processed dataset (about 162 MB in the verified setup).
3. In the Space settings, add `COUNTERPLAY_HF_DATASET_REPO=YOUR_ACCOUNT/counterplay-processed` as a variable and add `HF_TOKEN` as a **secret** with read access to that private Dataset. Do not copy the token into repository files.
4. On container startup, the bootstrap checks `COUNTERPLAY_DATA_DIR` (default `/app/data/processed`). It does nothing if no Dataset repo is configured, and downloads only missing required Parquets when the repo variable is set. If all nine files are already present, no download occurs. `/health` reports readiness after the normal API loader reads the files.

The Space and Vercel frontend are separate deploys. Set Vercel's `VITE_API_BASE_URL` to the Space's public API URL and set `COUNTERPLAY_CORS_ORIGINS` in the Space to the exact Vercel origin. Free-tier quotas, sleeping/cold starts, storage, and provider terms can change; confirm current limits and keep private-dataset access restricted.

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

The live-demo URL remains a placeholder above until the owner deploys and validates the service. Never put credentials or processed artifacts in Git, a Vercel build, or the Docker image.

## Roadmap

- Complete owner-approved deployment, private artifact provisioning, and a live end-to-end demo.
- Add coach feedback and further validated scouting views while retaining observed-data provenance.
- Explore scrim uploads and VOD-assisted workflows only as future work; neither is implemented or in scope for the current app.