# Build log

## Phase 0 — project setup

- **Asked:** Create the project skeleton described in `AGENTS.md` and wait for approval before later phases.
- **Built by:** Junie (`gpt-6-luna`).
- **Reviewed by:** Pending external review by Claude Opus 5.5, a different model as requested. A ready-to-paste review prompt will be provided at the phase checkpoint.
- **Did:** Added the Python package structure and configuration, required data exclusions and pre-commit guard, MIT license, README stub, map data placeholder, build log, and React/TypeScript frontend scaffold.
- **Owner changes:** None reported during Phase 0.
- **Verification:** `cd backend && uv run pytest` passed (4 tests); `cd frontend && npm run build` succeeded; `sh scripts/check-no-data.sh` and `git diff --cached --check` passed; no prohibited data files are staged.
- **Problems or targets missed:** Removed generated `backend/counterplay.egg-info/` from staging and ignored it, corrected the duplicate IntelliJ module entry and roots, and removed the extra blank line at the end of `AGENTS.md`. No Phase 0 targets missed.

## Phase 1 — ingest

- **Asked:** Proceed with Phase 1 after the Phase 0 checkpoint; stream all 857 GRID VALORANT series into the documented Parquet tables and validate the specified match, round, first-kill, and snapshot targets.
- **Built by:** Junie (`gpt-6-luna`).
- **Reviewed by:** Pending external review by Claude Opus 5.5 in a second Air session.
- **Owner decisions:** Infer `plant_site` from the planter event position, with the approved 1,500-unit snapshot-centroid and 2,000-unit alive-attacker fallbacks; mark inferred values and confidence, leave ambiguous sites null, and report per-map null counts.
- **Did:** Sparse-checked out GRID `val`, `val-ability-supplements`, and `meta` beside the project; documented the observed feed in `docs/data-format.md`; implemented streaming session tracking, event parsing, supplement joins, provisional per-map plant-site clusters, bounded parallel ingestion, and the seven Parquet tables. GRID files and processed Parquet remain untracked and uncommitted.
- **Verification:** `cd backend && uv run pytest -s` passed (21 tests). Full ingest: 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 290,310 plant-snapshot rows, and 85,138 economy rows; 272.07 seconds. Processed data is 143.60 MiB by CLI and 153M by `du -sh`. Zero valid-game round-integrity errors; Cloud9 won 2 Corrode rounds and NRG had 14/15 first kills; all 29,031 planted rounds have 10 snapshot rows.
- **Problems or targets missed:** GRID has 29 valid-session unscored/canceled round IDs; these were excluded from valid-game rows and scored rounds renumbered consecutively while preserving source IDs. Inactive substitutes and repeated plant snapshots were filtered/deduplicated. Inferred plant-site nulls were 0–0.55% by map (Bind: 10/1,818); no Phase 1 targets missed. Named site-region validation (≥95%) remains for Phase 2.