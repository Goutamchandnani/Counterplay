---
sessionId: session-261211-134815-4fgg
---

# Requirements

### Overview & Goals
Finish **Phase 0** of `AGENTS.md`: commit `phase-0: project skeleton`, push to `origin/main`, tag `phase-0`, then print the reviewer prompt for Claude Opus. After the owner says "go", build **Phase 1 (ingest)**: stream all 857 GRID VALORANT series into Parquet tables that pass the five Phase 1 data tests.

The builder is Junie throughout, on the same model from Phase 0 to Phase 6. The reviewer is a second Air session on Claude Opus. Both are recorded in `docs/build-log.md`.

### Scope
**In scope**
- Phase 0 clean-up and checkpoint (commit, push, tag, reviewer prompt).
- A hard stop after Phase 0 until the owner says "go" (AGENTS.md §5 and §6).
- Phase 1: a sparse clone of the data repo next to `Counterplay/`, notes on the event format, a single-series parser, the full ingest, the data tests, and the Phase 1 checkpoint.

**Out of scope**
- Full Phase 2 map transforms and all model/API/frontend work. Phase 1 will bootstrap provisional plant-site clusters; Phase 2 site-region calibration and validation are captured below.
- Committing any GRID data or files derived from it.

### Functional Requirements
**Phase 0 finish**
- `backend/counterplay.egg-info/` is untracked and git-ignored.
- `.idea/modules.xml` has a single module entry. On macOS, `Counterplay.iml` and `counterplay.iml` are the same file, so the second entry is a duplicate.
- `.idea/Counterplay.iml` points its source root at `backend` and its test root at `backend/tests`. Right now it points at `backend/src`, which doesn't exist.
- `AGENTS.md` has no trailing blank line, so `git diff --cached --check` passes.
- `uv run pytest` and `npm run build` are green, and the no-data check prints nothing.
- Pushed and tagged, with the commit hash reported to the owner.

**Phase 1** (targets from AGENTS.md §5)
- Parquet tables in `data/processed/`: `series`, `games`, `rounds`, `kills`, `casts`, `plant_snapshots`, `economy`.
- `test_series_count`: exactly 857 rows in `series`.
- `test_round_integrity`: round winners sum to the final map score, every round has exactly one winner, and round numbers are consecutive.
- `test_known_match`: in series `2843069` on Corrode, Cloud9 won exactly 2 rounds.
- `test_first_kills`: NRG got the first kill in 14 of 15 rounds (13–15 only if the definition difference is documented).
- `test_snapshots`: every planted round has exactly 10 active-player rows in its snapshot (up to 1% may be missing; report the count); inactive substitutes are excluded and repeated plant snapshots are deduplicated by player ID.
- Infer `plant_site` from the plant-event planter position; if unavailable, use the centroid of attackers within 1,500 units of the planter's snapshot position. If the planter is absent from the snapshot, use the centroid of alive attackers only when every alive attacker has a position and is within 2,000 units of that centroid; otherwise leave the site null. Phase 1 uses per-map DBSCAN clusters (`eps=1,500`, `min_samples=1`), deterministic centroid ordering, and nearest-cluster assignment. Set the site null when the nearest two clusters are within 10% distance; store `plant_site_source='inferred'`, the geometric distance-margin `plant_site_confidence`, candidate coordinates (`plant_x`, `plant_y`), and `plant_position_source`. Report null counts per map; target under 2% per map.
- The full ingest takes under 30 minutes and processed data stays under 2 GB. Both are measured and reported.
- Any target that is missed is reported honestly. Tests are never tuned and results are never hard-coded.
- **Phase 2 exit criteria:** build named site regions from Valorant API callouts plus plant-position clusters; test that at least 95% of plants land inside a site region; achieve a plant-site null rate under 2% on every map and remove the strict xfail from `test_plant_site_null_rates`.

### Non-Functional Requirements
- Files are streamed with `zstandard`. Nothing is ever fully decompressed.
- The data path comes from `STL_DATA_DIR` (via `counterplay.config.data_dir()`).
- Before every commit, stage files explicitly (never `git add -A`) and run `scripts/check-no-data.sh`.

# Technical Design

### Current Implementation
- `backend/pyproject.toml`: package `counterplay` (setuptools, uv, Python 3.11+) with the runtime dependencies already installed: zstandard, polars, duckdb, pyarrow, and the rest. Pytest runs from `backend/tests`.
- `backend/counterplay/config.py` provides `data_dir()` from `STL_DATA_DIR`. The Phase 1 `ingest/` reader, parser, supplement join, and CLI are implemented; `models/`, `stats/` and `api/` remain empty.
- The Phase 0 suite previously passed (4 tests); the latest Phase 1 backend run has 24 passed and 1 strict xfail for the computed plant-site null-rate target. Phase 2 must bring every map below 2% nulls and remove that xfail.
- The latest full ingest processed 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 295,670 plant-snapshot rows, and 85,138 economy rows in 276.70 seconds. The CLI reports 144.03 MiB; `du -sh data/processed` reports 153M. Valid-game round integrity passed; 8/29,575 planted rounds lack an exact 10-player snapshot; site nulls range from 0% to 6.26% by map (Bind 3.48%, Icebox 6.26%).
- `scripts/check-no-data.sh` runs through `.githooks/pre-commit`, with `core.hooksPath` set to `.githooks`.
- `frontend/` holds the Vite React TS scaffold and builds cleanly.
- The Phase 0 checkpoint is pushed; `phase-0` points to `57ba68b`, and `main` includes the later IntelliJ-root correction. The sibling data repo is sparse-checked out with `val`, `val-ability-supplements`, and `meta`; `docs/data-format.md` records the inspected schema and approved inferred plant-site method.
- The tracked `.idea/vcs.xml` deletion has been restored; the Phase 1 null-rate disposition and Phase 2 exit gate are recorded below.

### Data contract (from the starter repo's AGENTS.md)
- `val/events_{seriesId}_grid.jsonl.zst`: one envelope per line with keys `id, correlationId, occurredAt, seriesId, sequenceNumber, events[]`. Event keys are `id, type, actor, action, target, seriesState, seriesStateDelta, includesFullState`, with `type == actor.type-action-target.type`.
- `seriesState` is **partial** unless `includesFullState` is true. Partial states are merged by ID, and removals are explicit `!` events.
- Three files contain two feed sessions; `sequenceNumber` restarts at each `grid-started-feed`.
- Final results come from the last full state in each session or from `meta/games.csv` (`session`, `session_valid`). 58 series end with `valid: false`.
- Supplements join on `grid_event_id` = `events[].id` and `occurred_at` = `occurredAt`. All IDs are strings.

### Key Decisions
- **Sparse checkout adds `meta`.** The command in AGENTS.md checks out only `val` and `val-ability-supplements`, but the `meta/*.csv` files are needed for teams, players and game results. Run `git sparse-checkout set val val-ability-supplements meta`.
- **Read the schema before writing parsers.** Read the first few envelopes and the last one of series `2843069`, and record the real event types in `docs/data-format.md`. If the round-winner, first-kill or plant semantics are ambiguous, stop and ask the owner (AGENTS.md §6).
- **Event-driven extraction plus light state tracking.** Rows come from the event stream: round start/end, kills, plants, defuses. Full or merged state is used only for scores, economy and positions. This keeps memory low.
- **Scoreless valid round IDs are cancellations.** Valid games contain 29 observed no-winner rounds whose final scores match all `team-won-round` events; omit those canceled IDs and normalize scored rounds consecutively while preserving `source_round_number`.
- **Plant snapshots use active participants only.** Exclude `participationStatus='inactive'` entries and deduplicate by player ID within a planted round, keeping the latest plant snapshot.
- **Plant-site labels are inferred.** Use the owner-approved planter-position / snapshot-centroid fallback, provisional per-map DBSCAN clusters, a 10% ambiguity cutoff, and store candidate coordinates, position source, inferred site source, and geometric distance-margin confidence. Report per-map null counts; Phase 2 calibrates named regions from API callouts and plant-position clusters.
- **One process per series.** Use `ProcessPoolExecutor` over the series list. Each worker returns Polars frames, and the parent writes one Parquet file per table. This should meet the 30-minute target.
- **Only valid sessions count.** Games are flagged with `session_valid`. The integrity tests cover valid games; invalid ones are kept but excluded, and their count is reported.

### Proposed Changes
- `ingest/reader.py`: `iter_envelopes(path)` streams lines with `zstandard`, yields parsed envelopes, and tracks the session index.
- `ingest/parse.py`: `parse_series(series_id) -> dict[str, pl.DataFrame]` builds `games`, `rounds` (including consecutive scored-round numbers, original source numbers, candidate coordinates and inferred plant-site fields), `kills`, `plant_snapshots` and `economy`.
- `ingest/casts.py`: parses the supplement file and joins it to kills/rounds on `grid_event_id`, plus the round time.
- `ingest/run.py`: CLI `uv run python -m counterplay.ingest.run [--series ID] [--workers N]`. It reads `val/series.csv`, runs the worker pool, writes `data/processed/*.parquet`, and prints the elapsed time and total size.
- Tests share a session fixture in `tests/conftest.py` that loads the Parquet tables (Polars or DuckDB). If processed data is missing, the fixture **fails** with "run ingest first" rather than skipping silently.

### Data Models / Contracts
| table | key columns |
|---|---|
| series | series_id, date, tournament, team ids/names |
| games | game_id, series_id, session, valid, map, team_a, team_b, score_a, score_b, winner |
| rounds | game_id, round_number, source_round_number, attacking_team, winner, win_condition, plant_x, plant_y, plant_position_source, plant_site, plant_site_source, plant_site_confidence, plant_time_s, defused |
| kills | game_id, round_number, t_s, killer_id, victim_id, killer_xy, victim_xy, weapon |
| casts | game_id, round_number, t_s, player_id, ability, x, y, aim |
| plant_snapshots | game_id, round_number, player_id, team_id, x, y, alive |
| economy | game_id, round_number, team_id, loadout/credits (where available) |

### File Structure
```
backend/counterplay/ingest/{reader,parse,casts,run}.py   (new)
backend/tests/conftest.py, test_ingest_*.py               (new)
docs/data-format.md                                      (new)
.gitignore (+ *.egg-info/), .idea/modules.xml, .idea/Counterplay.iml, AGENTS.md, docs/build-log.md  (modified)
```

### Risks
- **Event semantics differ from what we expect** (for example, what counts as a round winner or first kill). Mitigation: document the semantics in `docs/data-format.md` and ask the owner.
- **GRID has no authoritative plant-site label or objective coordinate.** Phase 1 site labels are inferred from the approved position/centroid fallback and provisional per-map clusters; ambiguous nearest-cluster matches remain null and are reported per map.
- **Two-session files may duplicate rounds.** Mitigation: key everything by session and keep only the valid or final session.
- **Positions only exist at events.** Never interpolate or invent them.
- **Memory blow-up on 1 GB matches.** Mitigation: stream, and avoid storing full states.

# Testing

### Validation Approach
- Phase 0: `cd backend && uv run pytest`, `cd frontend && npm run build`, `sh scripts/check-no-data.sh`, and `git diff --cached --check` must all be clean before the commit.
- Phase 1: first ingest series `2843069` alone and sanity-check the Corrode game. Then run the full ingest and the whole pytest suite against `data/processed/`; report plant-site null counts per map and target under 2% for each map.

### Key Scenarios
- `test_series_count`: 857 rows.
- `test_round_integrity`: holds for valid games.
- `test_known_match`: Cloud9 won 2 rounds on Corrode.
- `test_first_kills`: NRG got 14 of 15 first kills.
- `test_snapshots`: no more than 1% of plants are missing an exact 10-active-player snapshot.
- Plant-site inference output reports null counts by map and targets under 2% null per map.
- Phase 2 validation targets: at least 95% of plant positions are inside their named site region; plant-site null rate under 2% on every map, with `test_plant_site_null_rates` xfail removed.
- Measure the ingest time (under 30 minutes) and the `du` of `data/processed/` (under 2 GB), and print both in the report.

### Edge Cases
- Two-session files and the 58 invalid series.
- Overtime rounds (numbering must stay consecutive).
- Rounds with no plant.
- Supplement events with no matching GRID event.
- `git ls-files` must never list `.zst`, `.jsonl`, `.parquet` or `.duckdb` files.

# Delivery Steps

### ✓ Step 1: Fix Phase 0 staging issues and verify
The Phase 0 tree is clean, all checks are green, and it is ready to commit.
- Add `*.egg-info/` to `.gitignore`, then `git rm -r --cached backend/counterplay.egg-info`.
- `.idea/modules.xml`: keep only the `Counterplay.iml` entry.
- `.idea/Counterplay.iml`: source root `backend`, test root `backend/tests`, exclude `backend/.venv`. Stage it together with `modules.xml`.
- Strip the trailing blank line from `AGENTS.md`.
- Run `cd backend && uv run pytest`, `cd frontend && npm run build`, `sh scripts/check-no-data.sh` and `git diff --cached --check`. All must be clean.

### ✓ Step 2: Commit, push and tag Phase 0, then stop for review
Phase 0 is on GitHub as `phase-0`, the reviewer prompt has been printed, and work pauses for the owner's "go".
- Update `docs/build-log.md`: builder Junie, reviewer Claude Opus (pending), problems hit (the egg-info, duplicate module and EOF fixes).
- `git commit -m "phase-0: project skeleton"`, then `git push origin main`, `git tag phase-0` and `git push origin phase-0`. If the push fails, stop and report.
- Print: "Review commit `<hash>` (tag `phase-0`) against AGENTS.md. Run `pytest` and the phase-0 tests. List bugs, hard-coded or faked results, data files committed, and any target numbers missed. Do not edit code; report only."
- **Stop.** Do not start Phase 1 until the owner says "go". Apply any review findings first as `phase-0: review fixes`.

### ✓ Step 3: Get the data and document the event format
The GRID data is available locally and `docs/data-format.md` describes the real event types used for rounds, kills, plants and economy, including the owner-approved inferred plant-site method.
- From the folder that contains `Counterplay/`: sparse-clone `stl-hackathon-2026-grid-starter` with `git sparse-checkout set val val-ability-supplements meta`.
- Read the starter repo's README event-format section.
- Inspect the first few envelopes and the last one of `val/events_2843069_grid.jsonl.zst`, plus its supplement file.
- Record the event types, the round-winner and first-kill definitions, how session and validity are handled, and where positions and economy appear.
- If the semantics are unclear, ask the owner before parsing.

### ✓ Step 4: Build the single-series parser
Running `python -m counterplay.ingest.run --series 2843069` produces correct tables for that series.
- Add `ingest/reader.py` (streaming plus session tracking), `ingest/parse.py` (games, rounds, kills, inferred plant sites, plant_snapshots, economy) and `ingest/casts.py` (supplement join on `grid_event_id`).
- Spot-check the Corrode game: Cloud9 won 2 rounds and NRG got 14 of 15 first kills.
- Run the no-data check, then commit `phase-1: single-series parser`.

### ✓ Step 5: Run the full ingest of all 857 series
`data/processed/*.parquet` holds all seven tables, with the time and size measured.
- Add parallel workers and Parquet writing to `ingest/run.py`; read the series list from `val/series.csv`; flag `session_valid` from `meta/games.csv`.
- Run the full ingest and record the elapsed time (target under 30 minutes) and `du` (target under 2 GB).
- Run the no-data check, then commit `phase-1: full ingest`.

### ✓ Step 6: Add the Phase 1 data tests and close the phase
All five required Phase 1 tests pass (or any miss is documented), per-map plant-site null counts are reported against the under-2% target, the phase is pushed and tagged `phase-1`, and the reviewer prompt has been printed.
- Add `tests/conftest.py`, which fails if processed data is missing.
- Add `test_series_count`, `test_round_integrity`, `test_known_match`, `test_first_kills` and `test_snapshots`. `test_snapshots` reports missing or non-10-active-player counts.
- Add a computed plant-site inference check/report for per-map null counts; do not hard-code expected labels or percentages.
- Run the whole `uv run pytest`. Commit `phase-1: ingest tests`.
- Update `docs/build-log.md` with timings, sizes and any misses with explanations.
- Push `main`, tag and push `phase-1`, print the reviewer prompt, and stop for "go".

### ✓ Step 7: Apply Phase 1 review fixes and publish
Fix validated review findings, record transparent data-quality counts, run a fresh full ingest and the backend suite, then commit as `phase-1: review fixes` and push `main` without moving the existing phase tag.
- Recognize team-level plant completion; ensure bomb-outcome rounds and `defused` rounds cannot remain unplanted, and test that invariant against all rounds.
- Derive one first kill per round from the earliest timed kill when GRID flags are missing or duplicated; document the tie/definition and verify Corrode's 14/15 result.
- Report winnerless rounds dropped, the series with no games, and known kill/cast/economy data gaps in tests or build log.
- Run the full ingest, all backend tests, `scripts/check-no-data.sh`, and the tracked-data scan; update `docs/build-log.md` with accepted findings and actual results.
- Explicitly stage only intended files, commit with the requested message, push `main`, and report the commit hash and reviewer prompt.

### ✓ Step 8: Defer the plant-site null-rate target to Phase 2
Preserve the computed under-2% per-map assertion as a strict expected failure until Phase 2 site regions resolve the known Bind and Icebox misses.
- Mark `test_plant_site_null_rates` with `xfail(strict=True)` and the owner's exact reason; do not weaken its assertions.
- Add "plant_site null rate under 2% on every map, xfail removed" as a Phase 2 exit criterion and record the current miss in `docs/build-log.md`.
- Restore the tracked `.idea/vcs.xml` and verify the backend tests and no-data/whitespace checks.