# Counterplay

Counterplay is a tactical scouting workbench for VALORANT coaches, designed to
connect match analysis with plan testing and execution review.

This project is being built for the Cloud9 x JetBrains “Sky’s The Limit” 2026
hackathon. The current repository is the initial project skeleton; data
ingestion and product features are planned for later phases.

## Project layout

- `backend/` — Python API, analysis, data processing, and tests.
- `frontend/` — React and TypeScript application.
- `data/maps/` — public map metadata and assets.
- `docs/` — project methodology and build log.

## Development

The backend targets Python 3.11 or newer and is managed with `uv`:

```sh
cd backend
uv run pytest
```

The frontend uses npm:

```sh
cd frontend
npm install
npm run dev
```

Set `STL_DATA_DIR` to the location of the separately downloaded GRID starter
repository when working with match data. Official match data is not included
in this repository.