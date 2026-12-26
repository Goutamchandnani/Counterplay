---
sessionId: session-261211-134815-4fgg
---

# Requirements

### Overview & Goals
Record the clean Phase 5 Junie review, close its null-region fail-closed edge case in a separate cleanup commit, then implement **Phase 6: FastAPI backend**. The API exposes the existing breakdown, stress-test, adherence, team/series, health, and cached-map capabilities through typed Pydantic v2 contracts, with warm requests backed by a shared loaded data store.

This is a proposal only; implementation remains pending the owner's approval. Keep the existing Phase 5 commit/tag unchanged and record builder, reviewer, measurements, self-review, and any limitations in `docs/build-log.md`.

### Scope
**In scope**
- Record the clean Phase 5 review and fix the null `plant_site_in_region` fail-closed edge case before Phase 6, in its own cleanup commit.
- Build the FastAPI backend in `backend/counterplay/api/`: typed Pydantic v2 contracts, app factory, shared lifespan-loaded store, CORS, all requested routes, and stable HTTP error mapping.
- Reuse the Phase 3–5 stats services and the existing offline map cache; serve map PNGs only through the guarded cache helper.
- Add synthetic `TestClient`/schema coverage and `requires_data` tests for real-data routes, the 1.5-second warm timing targets, and Sentinels generality.
- Document the API contract, log Phase 6, self-review against `AGENTS.md` §5, and publish `phase-6` without moving `phase-5`.

**Out of scope**
- Frontend, AI notes, deployment, retraining or changing Phase 3–5 analytics semantics, new ingest fields, network fetching, and committing GRID, processed data, or model prediction caches.

### Functional Requirements
- `GET /health` reports whether processed inputs and both OOF artifacts are loaded; the app remains importable and health remains available when data is missing.
- `GET /teams` lists unique IDs/names; `GET /series?team=` lists series dates, opponent and maps, optionally filtered by team ID or name.
- `GET /series/{id}/breakdown?team=` delegates to Phase 3 breakdown with the preloaded tables and OOF predictions.
- `POST /plan/stress-test` delegates to Phase 4 validation/engine, preserving selected-series cutoff and display-only markers; `POST /plan/adherence` delegates to Phase 5 scorecard.
- `GET /maps/{name}` returns cached metadata, transform, site regions, dimensions and image URL; `GET /maps/{name}/image` serves the cached PNG without network access or client-supplied paths.
- Invalid request schemas/windows return 422, unknown teams/series/maps return 404, invalid cross-field selections return 400, and unavailable processed inputs return 503 with a stable error body.
- Warm breakdown for Cloud9 series `2843069` and a representative stress test each respond under 1.5 seconds; Sentinels works across listing and all team-dependent analytics routes.

### Non-Functional Requirements
- Load processed Parquet and OOF frames once per application lifespan; do not retrain models or repeatedly read files per request.
- `create_app(store=None)` accepts an injected in-memory store without disk reads, enabling synthetic tests with no `data/processed/` directory.
- Keep routes thin, analytics semantics in existing services, response models explicit, map serving offline and path-safe, and all GRID/processed/prediction data untracked.

# Technical Design

### Current Implementation
- `backend/counterplay/api/__init__.py` currently contains only the package docstring; no application, router, schemas or store exists.
- `backend/pyproject.toml` already declares FastAPI, Pydantic v2, `httpx` and `uvicorn`.
- `backend/counterplay/stats/breakdown.py:build_series_breakdown` consumes games, rounds, kills, pre-round OOF and in-round OOF frames. OOF files are written under `data/processed/models/` by `models/pre_round.py` and `models/in_round.py`.
- `backend/counterplay/stats/stress_test.py` exposes `validate_request` and `run_stress_test`; `stats/adherence.py` exposes `build_adherence_scorecard`; these existing services accept Polars frames and return computed Python structures.
- `backend/counterplay/maps.py` provides offline supported maps, regions, coordinate conversion and guarded `minimap_path`; map metadata is loaded from its local cache, but transform fields currently have no public response helper. `backend/tests/conftest.py` provides `requires_data` skipping with the message `run ingest first`.

### Key Decisions
- **Lifespan data store:** use `create_app(store=None)` and a typed store in `app.state`; injected test stores bypass disk access. Normal startup loads required processed tables and OOF files once, while missing files leave readiness false rather than crashing app construction.
- **Thin API adapter:** isolate Pydantic/HTTP concerns in `counterplay.api`; delegate breakdown, matching/statistics and adherence scoring to their existing modules without duplicating logic.
- **Explicit status mapping:** 422 for schema/window validation, 404 for unknown team/series/map, 400 for invalid domain combinations, and 503 when processed data is unavailable.
- **Offline map assets:** use `counterplay.maps` for cache metadata, transforms and image paths; do not fetch data on requests or accept arbitrary filesystem paths.
- **CORS:** parse comma-separated origins from `COUNTERPLAY_CORS_ORIGINS`, default to `http://localhost:5173`, and avoid wildcard credentials.

### Proposed Changes
- Add the app factory, lifespan, store, Pydantic schemas and route modules under `backend/counterplay/api/`; load the route-required table/OOF set once and report missing inputs.
- Expose a public cached-metadata helper from `backend/counterplay/maps.py` so map responses can return canonical transform values alongside regions and image details.
- Build `/health`, `/teams`, `/series`, both map routes, then analytics routes that call existing services; centralize team resolution and exception-to-status mapping.
- Use dependency-injected in-memory stores for synthetic tests and `requires_data` for real-data checks; do not retrain or read per request.
- Add `docs/api.md` with OpenAPI-facing schemas/examples, status codes, readiness and `COUNTERPLAY_CORS_ORIGINS`; update `docs/build-log.md` with Phase 5 cleanup and Phase 6 results/self-review.

### Data Models / Contracts
- `ApiDataStore` holds Polars frames for `series`, `games`, `rounds`, `kills`, `plant_snapshots`, `player_events`, `economy`, `pre_round_oof` and `in_round_oof`, plus readiness/missing-input diagnostics.
- Stress-test request mirrors `StressTestRequest`; adherence request carries team, plan site/time window and series or map scope. Breakdown has a `series_id` path and `team` query. Responses use explicit Pydantic v2 models that preserve nullable service values, counts, confidence/fallback metadata, rule denominators and observed-coordinate provenance.
- Health includes readiness; map response includes canonical name, transform, regions, image dimensions and image URL. Error body is stable (`code` and `detail`); statuses follow the requirements contract.

### Architecture Diagram
A shared lifespan-owned store supplies typed routes; handlers delegate to the existing stats and map services and return validated schemas.
```mermaid
graph LR
LIFE[FastAPI lifespan] --> STORE[app state data store]
FILES[Processed and OOF Parquet] --> STORE
CLIENT[HTTP client] --> ROUTES[Typed API routes]
STORE --> ROUTES
ROUTES --> STATS[Phase 3 to 5 services]
ROUTES --> MAPS[Offline map cache]
STATS --> RESP[Pydantic responses]
MAPS --> RESP
```

### File Structure
```
backend/counterplay/api/{app,schemas,routes,store}.py (new; app factory, lifecycle, models, handlers)
backend/counterplay/maps.py                            (modify; public cached metadata/transform response helper)
backend/counterplay/stats/adherence.py                 (modify; null region fails closed)
backend/tests/test_api.py and focused API tests        (new; injected synthetic and requires_data cases)
backend/tests/test_adherence.py                        (modify; null region regression)
docs/api.md                                            (new; frontend-facing endpoint/OpenAPI contract)
docs/build-log.md                                      (modify; review, cleanup, Phase 6 results)
.junie/plans/phase0-finish-and-phase1-ingest.md        (modify; current proposal and delivery state)
```

### Risks
- **Missing/incomplete production data:** keep the app and health route available, but mark it not ready and return 503 from data-dependent routes instead of partial or empty analytics.
- **Service/response drift:** explicitly model optional fields and test real service results through response validation, avoiding accidental coercion or response failures.
- **Team ambiguity and domain errors:** resolve by valid game IDs/names and fail explicitly rather than choosing an arbitrary match.
- **Performance and asset safety:** measure warmed requests separately from load time and only serve image paths returned by `minimap_path`.

# Testing

### Validation Approach
- Use injected synthetic stores and FastAPI `TestClient` to validate routes, Pydantic v2 contracts, readiness, and stable errors without `data/processed/`.
- Mark real-data tests with `requires_data`; when Parquet or OOF inputs are missing, preserve the existing `run ingest first` skip behavior.
- Run the complete backend suite, no-data guard, tracked prohibited-data scan, and whitespace checks before publication.
- Self-review against `AGENTS.md` §5 Phase 6 for route coverage, response-time targets, CORS, error/readiness behavior, team generality, data leakage, and accidental data inclusion.

### Key Scenarios
- Exercise every route, including not-ready health, filtered/unfiltered series, breakdown, stress-test with cutoff/markers, adherence, map metadata, and cached PNG image delivery.
- Validate successful and invalid request models; check 400 for invalid domain combinations, 404 for unknown team/series/map, 422 for malformed bodies/windows, and 503 when processed data is unavailable.
- Verify map/image routes use committed offline cache and reject paths outside `data/maps/`; synthetic tests must not read local files or use network access.
- `requires_data` checks cover Cloud9 series `2843069`, a dynamic Sentinels series across series/breakdown/stress-test/adherence, and warmed breakdown/stress-test requests each under 1.5 seconds.

### Edge Cases
- Missing individual Parquet/OOF files, empty or malformed frames, app startup without data, and injected store startup without disk reads.
- Team name versus ID, unknown/ambiguous team, team not in requested series, unknown map/site, invalid/inverted/non-finite windows, and optional scope combinations.
- Nullable analytics fields and response model compatibility; case/punctuation variants in map names; missing cached image; image-path traversal attempts.
- Measure only warm requests after app state is populated; report timings and do not count cold-load time toward the 1.5-second target.

# Delivery Steps

### ✓ Step 1: Publish the Phase 1.1 review checkpoint
The exact reviewed Phase 1 fix commit is tagged and the clean review result is recorded without rewriting Phase 1 history.
- Create `phase-1.1` at `15aab98978d59004eaf79193e44e373d74c7ec66` and push the tag; do not move `phase-1`.
- Record Claude Opus 5.5's clean review, its verification results, and the `.1` follow-up-tag policy in `docs/build-log.md`.
- Commit and push the build-log update on the current branch; if a tag or push fails, stop and report.

### ✓ Step 2: Fetch and define the committed map cache
The repository contains offline Valorant API metadata, minimap images, and reviewable per-map named-site geometry.
- Add `scripts/fetch_maps.py` as the sole explicit network-fetch workflow; cache the API response and competitive-map minimaps under `data/maps/`.
- Add a reviewable site-region JSON per map under `data/maps/site-regions/`, mapping API callouts to named plant clusters and recording region geometry, radius, and coordinate conventions; omit raw plant points.
- Keep GRID plant coordinates and processed match data out of committed map artifacts.
- Ensure ingest, tests, and CI use only the local cache.

### ✓ Step 3: Implement the shared map service and ingestion integration
Map transforms and named-site assignment use the same committed geometry throughout the backend.
- Add `backend/counterplay/maps.py` to load cached map metadata and region JSON, normalize map names, and expose `game_to_minimap(x, y, map)` using the owner-confirmed axis-swapped transform, plus deterministic containment/assignment helpers.
- Update `backend/counterplay/ingest/run.py` to assign named sites from the shared geometry while preserving position source, confidence, and null semantics.
- Emit full-ingest counts for all plant-position sources and unresolved positions; do not change fallback thresholds to manufacture activity.
- Add cached-data unit tests for map transforms, site-region loading, and assignment; tests must not use the network.

### ✓ Step 4: Diagnose position data, implement approved fallbacks, and validate Phase 2
First complete and present a read-only diagnosis; only then edit code. Preserve cached region geometry initially and do not make further geometry changes to solve missing positions. Before any commit, show the owner the requested per-map metrics, test results, and regenerated local Bind/Icebox PNGs, then wait for approval.
- Diagnosis first: for Bind and Icebox split current null rows into no usable position versus position outside every region, and explain zero snapshot-planter fallback hits by checking the time window and player-ID matching.
- Implement ordered position sources after plant-event position: planter in nearest snapshot within ±5 seconds; defuser at defuse start/event; spike location on detonation/defuse if present; existing attacker centroid. Persist source and confidence and add a unit test for each fallback.
- Accept a centroid-derived site only when the point is inside its named region or within 300 game units; otherwise set the site null and source `centroid_rejected`. Report rejected counts per map.
- Split `geometry_null_rate` (position exists but no site; <2% for maps with ≥100 plants) from `missing_position_rate` (reported, not gated); remove the strict xfail only when geometry-null passes.
- Consider simple region widening only for Icebox A/B and Bind B, only if positions identify those clusters outside regions, and only if every held-out containment result still passes. Do not tune geometry for missing-position nulls.
- Run a fresh full ingest and complete backend suite; report all source counts, unresolved positions, centroid rejections, containment, and both null rates per map. Report smaller maps without gating them.
- Regenerate `docs/debug/bind.png` and `docs/debug/icebox.png` and present both overlays with the metrics and tests. Keep all GRID-derived PNGs untracked. **Stop for owner approval before documentation finalization/commit/push/tag; if approved, finish docs, checks, explicit staging, commit `phase-2: map service, site regions, position fallbacks`, push, tag `phase-2`, and print the reviewer prompt.**

### ✓ Step 5: Publish the existing Phase 2 tag
Publish the existing local `phase-2` tag without moving it, retrying timeouts no more than three times, and confirm the remote tag points to the same commit.
- Run `git push origin phase-2`; retry only if it times out, up to three total attempts.
- Confirm with `git ls-remote --tags origin` that `phase-2` is present and points to the existing commit. Stop if publication fails.

### ✓ Step 6: Commit reproducible site-region fitting
Add a deterministic `scripts/fit_site_regions.py` and a test proving regenerated JSON matches the committed regions within rounding.
- Refit from current processed data with a documented, deterministic plant-position clustering method, `max(1200, 1.12 × training p95)` radii, and held-out split `SHA-256(series_id)[:8] mod 5`; fix sorting and one-decimal rounding so repeated runs are byte-identical.
- Preserve Bind/Icebox API callout anchors, Bind B radius 1,250, Icebox A radius 2,070, and Icebox B's existing radius without widening; do not include raw plant points in committed artifacts.
- Regenerate candidate geometry, run a fresh full ingest and tests, then present per-map all/held-out containment before committing. If any map with ≥100 plants is below 95% held-out containment, stop and report without adjusting radii to rescue it.
- After owner approval, stage only the fitter, focused test, and regenerated region JSON, then commit this geometry change separately.

### ✓ Step 7: Record explicit site-region membership
Persist whether each positioned plant is inside a named circle and distinguish nearest-site labels assigned outside all circles.
- Add `plant_site_in_region` and use `plant_site_source=nearest_outside_region` for positioned outside-circle assignments, keeping site labels unchanged.
- Add focused tests and commit this change separately.

### ✓ Step 8: Clarify geometry metrics and documentation
Rename the tie-or-missing site-null metric and document that held-out containment is the meaningful geometry gate.
- Rename `geometry_null_rate` to `tie_or_missing_null_rate` in tests and docs; state in `docs/data-format.md` that held-out containment is the real geometry gate.
- Add focused validation and commit separately.

### ✓ Step 9: Record review findings and Ascent's fragile margin
Document the Phase 2 review and accepted fixes in `docs/build-log.md`.
- Record Ascent's former held-out containment as 95.25% on 379 plants, the Phase 2.1 refit and each old/new center, and caution Phase 3 not to treat the prior margin as comfortably clear.
- Record that the review found no other issues requiring Phase 2 rework; commit the log update separately.

### ✓ Step 10: Make the containment report unambiguous
Replace the implicit conditional/string concatenation in `backend/tests/test_ingest_data.py` with explicit formatting.
- Run the focused test and commit this test-output-only cleanup separately.

### ✓ Step 11: Ignore macOS metadata
Add `.DS_Store` to `.gitignore` and verify existing files are not staged accidentally.
- Commit only `.gitignore` separately.

### ✓ Step 12: Align tracked IDE module configuration
Commit the existing `.idea` module rename and `modules.xml` update so tracked configuration matches the IDE.
- Stage only the intended module files, inspect the staged diff, and commit separately.

### ✓ Step 13: Run final checks and publish Phase 2.1
Run the full backend suite and repository data/whitespace safeguards, then push the branch and publish a new follow-up tag without moving prior tags.
- Verify full tests, `scripts/check-no-data.sh`, the tracked prohibited-data scan, and staged whitespace checks.
- Push the branch, create and push `phase-2.1`, and confirm it with `git ls-remote --tags origin`; stop on push failure.
- Stop after publication and wait for owner approval before Phase 3.

### Owner-approved Phase 3 extension
Phase 2.1 is complete. The owner has authorized Phase 3; this extension supersedes the earlier Phase 3 out-of-scope note. Follow `AGENTS.md` §5 Phase 3, preserve the existing Phase 2 tags, and do not begin implementation until the owner approves this short plan.

### ✓ Step 14: Audit Phase 3 data and feature contract
Before model implementation, verify the local processed tables contain the inputs needed for pre-round and in-round examples; document target/feature definitions, missingness, state reconstruction, and strict as-of-time boundaries. Raise any ambiguity rather than inventing fields or labels.
- First, register a `requires_data` pytest marker and apply it to all tests that require `data/processed/`; when required Parquet tables are missing, skip them with the reason `run ingest first`.
- Confirm game grouping and label coverage, round-side/economy/score fields, kill timestamps and alive-player reconstruction, plant/timing availability, and the source of each feature.
- Define the training/evaluation unit and baseline, prevent winner/future-event fields from entering features, and choose a deterministic OOF artifact location under ignored processed output.
- Record the verified contract and any limitations before proceeding to model work.

### ✓ Step 15: Implement and validate the pre-round model
Implement the Phase 3 pre-round win-chance model from side, economy, and score state, with reproducible training and game-grouped out-of-fold predictions.
- Add focused tests for feature construction, missing values, target orientation, and game-level fold isolation.
- Use only out-of-fold pre-round predictions when computing expected rounds in the breakdown; never substitute in-sample predictions.
- Commit this model checkpoint separately; keep fitted artifacts and prediction data out of Git.

### ✓ Step 16: Implement and validate the in-round model
Implement the in-round model from players alive per side, time, planted state, and time since plant, using only evidence available at each prediction time.
- Extend ingest to preserve the round-start active roster, timestamped kill and revival transitions (including `player-selfrevived-player`), and the terminal `team-won-round` time; use the pre-round model at round start, then sample observed kill/revival/plant state changes strictly before the outcome, using only events at or before each sample time.
- Use five-fold `GroupKFold` by game; save OOF predictions and evaluate accuracy ≥0.75, log-loss ≤0.46 and better than the base-rate log-loss.
- Use a model with monotonic constraints on attacker/defender players alive so the attacker-alive monotonicity requirement holds by construction; test the constraints and no game leakage, and test 10-bin calibration (mean absolute predicted/observed gap ≤0.07). Do not tune thresholds or hard-code results to satisfy tests.
- Commit this model checkpoint separately and document any unmet metric honestly.

### ✓ Step 17: Implement Series Breakdown statistics
Build breakdown outputs for actual and expected rounds per map, costliest rounds, first-kill rates, and league percentiles computed over every team-series.
- Add tests for the full team-series percentile population, percentile bounds, perspective changes, and costliest-round ordering.
- Validate series `2843069` from Cloud9's perspective: Corrode expected wins 4.5–8.5 with actual 2; total actual 25 and expected 27–34. Explain any miss without changing tests to force a pass.
- Commit the breakdown checkpoint separately and document the feature, model, and metric definitions.

### ✓ Step 18: Self-review, verify, and publish Phase 3
Before tagging, reread `AGENTS.md` §5 Phase 3 and critically self-review leakage, hard-coded/tuned values, silent fallbacks, untested paths, and assumptions against the verified data. Record findings, fixes, uncertainties, every target result, and builder/reviewer model information in `docs/build-log.md`.
- Run the full backend test suite and verify all Phase 3 targets; report any misses and their evidence honestly.
- Run the repository's no-data and tracked-data scans plus whitespace checks; stage only intended files, commit the review/report, and push the branch.
- Create and push `phase-3` without moving prior tags; confirm the remote tag points to the intended commit. Stop on any push failure.
- Print a ready-to-paste independent reviewer prompt for Claude Opus 5.5 and stop before Phase 4.

### ✓ Step 19: Treat post-round plants as unplanted
Add and validate `planted_before_outcome` at ingest; post-round plants must count as unplanted for site labels, snapshots, Phase 2 containment, and in-round state examples, while remaining in the model as unplanted rounds.
- Preserve the post-outcome exclusion and report before/after plant counts; regenerate site regions from cleaned plants with `RADIUS_SCALE=1.12` and verify byte-identical regeneration.
- Keep the 95% held-out gate for qualifying maps, with an explicit owner-approved Ascent exception requiring at least 337/356 held-out and 97% all-data containment; document why planter-position proxies miss the circular regions and that the 1.062362 experiment was rejected without per-map hand tuning.
- Add focused tests for the timestamp boundary and affected derived tables; commit the post-round fix, transition-row metric gate, and 1.12 refit together as directed.
- Run the region-regeneration test and full suite; retain the transition-row-only in-round quality gate and report all-row metrics ungated.

### ✓ Step 20: Make pre-round team probabilities complementary
Generate one attacker-perspective OOF probability per round and derive each team's perspective as `p` and `1 - p`.
- Add a test proving both team probabilities sum to one per round and expected rounds sum to rounds played; commit separately.

### ✓ Step 21: Keep costliest-round swings within the in-round model
Start each round timeline at `t=0` with the in-round 5v5 unplanted state and calculate all subsequent swings using in-round OOF probabilities only.
- Show Cloud9's top three costliest rounds before and after (baseline: Lotus R2 0.569, Lotus R5 0.555, Corrode R11 0.549); retain existing ordering/validity checks and commit separately.

### ✓ Step 22: Test pre-round OOF model quality
Assert pre-round OOF log-loss is lower than the base-rate log-loss and report accuracy, log-loss, and calibration.
- Commit this focused quality-test change separately.

### ✓ Step 23: Add specification-named Phase 3 tests
Provide the exact test names `test_model_quality`, `test_calibration`, `test_monotonic`, `test_breakdown_c9_nrg`, and `test_percentiles`.
- Check monotonicity on a grid using the real trained in-round model; wrappers may reuse existing assertions. Commit separately.

### ✓ Step 24: Document Phase 3 review semantics
Record the inclusive percentile convention (including the selected team-series) and post-round-plant finding in `docs/data-format.md` and `docs/build-log.md`.
- Commit documentation separately after the corresponding computed results are available.

### ✓ Step 25: Self-review, verify, and publish Phase 3.1
Re-read `AGENTS.md` §5 and critically review leakage, hard-coded/tuned values, silent fallbacks, untested paths, and assumptions; log findings, fixes, uncertainties, targets, and builder/reviewer model information.
- Re-run full ingest, model generation, and the complete backend suite; stop and report if any Phase 3 target or Cloud9–NRG range fails, without tuning to recover it.
- Run no-data, tracked-data, and whitespace safeguards; explicitly stage only intended files; push `main`, tag and push `phase-3.1` without moving `phase-3`, and confirm with `git ls-remote --tags origin`.
- Print the independent Claude Opus 5.5 reviewer prompt and stop before Phase 4.

### ✓ Step 26: Fix Phase 3.1 review findings
The two reviewed edge cases have explicit, regression-tested behavior and the review outcome is recorded before Phase 4 work begins.
- Inspect the pre-existing `.idea/counterplay.iml` and plan-file diffs; preserve unrelated local edits and stage only intentional changes.
- Update `docs/build-log.md` with the fresh Phase 3.1 review verdict, verification, and both accepted non-blocking findings.
- Update `backend/counterplay/stats/breakdown.py` so rounds with no in-round OOF observations cannot appear in costliest rankings with a synthetic zero swing; add a regression in `backend/tests/test_breakdown.py`.
- Update `backend/counterplay/models/in_round.py` to fail closed or raise explicitly for missing/null `planted_before_outcome`; add regressions in `backend/tests/test_in_round.py`.
- Run focused tests and commit this cleanup first as `phase-3.1: review fixes`, without moving `phase-3.1`.

### ✓ Step 27: Implement plan matching and strict historical cutoff
`counterplay.stats.stress_test` selects only eligible opponent rounds and applies a tested point-in-time cutoff.
- Add the service's pure request validation, opponent-round matching, and chronology helpers using `games`, `rounds`, and `series` fields already emitted by ingest.
- Match the requested map, the opponent's side opposite the plan side, named site, `planted_before_outcome`, and optional inclusive plant-time window; define no-window behavior.
- Use comparable `games.started_at` and `series.date` values; exclude the selected series plus equal/later or ambiguous chronology, and apply the same cutoff to league candidates.
- Treat route/utility marker points as display-only metadata and document the limitation that GRID provides event-sampled positions, not continuous paths or utility landing spots.
- Add synthetic tests for matching boundaries, side/outcome perspective, and same-series/equal/later/unknown chronology.

### ✓ Step 28: Add Wilson, league baseline, low-sample and spatial results
The engine returns interpretable opponent and league statistics together with only observed, map-transformed positions.
- Compute wins, `n`, win rate, and the two-sided 95% Wilson interval for the plan-side outcome.
- Compute a league rate using the same map, side, site, time-window, and temporal eligibility criteria; preserve sample statistics and mark the league fallback when `n < 8`.
- Enrich matched rounds with available defender positions from `plant_snapshots` and kill locations from `kills`, using `counterplay.maps.game_to_minimap` and preserving source/time provenance.
- Add synthetic tests for the 7/16 Wilson reference, low-sample behavior, null coordinates, and transform integration.

### ✓ Step 29: Validate Phase 4 targets and document semantics
The required Lotus/NRG target, full test suite, matching contract, and Phase 4 self-review are reported without changing criteria to force a pass.
- Add `test_wilson`, `test_lotus_nrg`, `test_low_sample_flag`, and `test_no_leakage` with data-backed tests marked `requires_data`.
- Run Lotus B attacks against NRG defending and report measured wins, sample count, rate, interval, and league baseline; if a target misses, stop and report the evidence.
- Update `docs/data-format.md` with matching, outcome perspective, temporal cutoff/fail-closed behavior, markers, coordinates, Wilson and fallback semantics; log asked/done/models/problems/results in `docs/build-log.md`.
- Run full `cd backend && uv run pytest`, `sh scripts/check-no-data.sh`, tracked prohibited-data scan, and whitespace checks. Critically self-review against `AGENTS.md` §5 and list fixes and remaining uncertainties.

### ✓ Step 30: Publish Phase 4 and stop for review
The final Phase 4 commit is pushed and tagged `phase-4`, all checks are recorded, and work pauses for the independent review.
- Explicitly stage only intended files; leave unrelated `.idea` changes untouched and do not commit GRID or processed data.
- Create the final commit `phase-4: stress-test engine`, push `main`, create/push `phase-4`, and confirm the remote tag without moving `phase-3` or `phase-3.1`; stop if a push fails.
- Print the ready-to-paste Claude Opus 5.5 reviewer prompt scoped to `git diff phase-3.1..phase-4`, and stop before Phase 5.

### ✓ Step 31: Exclude dead plant-time defenders
Defender-position output contains only players alive in the plant snapshot.
- Filter `plant_snapshots` to `alive == true` in `counterplay.stats.stress_test`.
- Add a regression test proving dead defenders are omitted while live defenders remain.

### ✓ Step 32: Enrich kill locations and exclude post-round events
Kill overlays retain side and phase provenance and exclude kills after the round outcome.
- Add killer/victim team IDs, attacker/defender side labels, and `pre_plant`/`post_plant` phase labels compared with `plant_time_s`.
- Exclude kills with `event_time_s > outcome_time_s` using the matched round's terminal timestamp; test labels and strict post-outcome exclusion.

### ✓ Step 33: Clarify matching scope and temporal semantics
Response caveats and data-format documentation state all sample boundaries explicitly.
- Document that both opponent and league rates condition on `planted_before_outcome=true`, excluding failed pre-plant executes.
- Document that `request.team` is validated but opponent history includes matches against every team, and that chronology is filtered per game using `game.started_at < selected series' earliest valid game start`.

### ✓ Step 34: Strengthen the real-data leakage regression
The selected-series test directly verifies strict cutoff behavior and proves later opponent rows were removed.
- Assert each kept opponent and league row starts strictly before the selected series' earliest valid game start and the selected series is absent.
- Assert a real later-row removal for series `2843069`, including the expected opponent sample reduction from 15 to 10.

### ✓ Step 35: Record review fixes and publish Phase 4.1
The focused review-fix commit is pushed and tagged `phase-4.1`, without moving `phase-4`.
- Record Claude Opus 5.5's review and accepted fixes in `docs/build-log.md`; inspect the pre-existing `.idea/counterplay.iml` and plan changes before staging.
- Run `cd backend && uv run pytest -q -s`, `sh scripts/check-no-data.sh`, the tracked prohibited-data scan, and whitespace checks; stage only intended Phase 4.1 files.
- Commit `phase-4.1: review fixes`, push `main`, tag and push `phase-4.1`, and confirm the remote tag; stop on push failure and then stop for a fresh Junie review.

### Owner-approved Phase 5 plan
Phase 4.1 is published and reviewed. This plan records the required review outcome and implements the Phase 5 adherence engine.

### ✓ Step 36: Record the Phase 4.1 review outcome and timestamp contract
`docs/build-log.md` records the fresh review result and why equal event/outcome timestamps are valid.
- Add the Junie review outcome for `927d6e0`.
- State that `event_time_s <= outcome_time_s` remains intentional because a round-winning elimination kill may share the outcome timestamp.
- Keep this documentation update separate from the Phase 5 implementation commit.

### ✓ Step 37: Implement seven evidence-backed adherence rules
`counterplay.stats.adherence` evaluates the seven documented rules using only current processed tables.
- Add pure helpers for valid-round selection, rule evaluation, applicability/status reasons, and stable per-round identifiers.
- Implement the target-site/time window, before-outcome plant, opening duel, early survival, 3-second trade, post-plant conversion, and plant-time man-advantage rules with the thresholds and missing-evidence semantics in the proposal.
- Add synthetic tests for each rule's `met`, `missed`, and `not_applicable` paths, inclusive boundaries, and missing evidence; do not use fixed match outputs.

### ✓ Step 38: Aggregate scorecards and validate team/series behavior
The engine returns per-rule denominators, adherence and outcome rates, and drill-down records for Cloud9 and another team.
- Compute `applicable_n`, null-on-zero adherence, wins/denominators and win rates for met and missed statuses, plus a status record for every scored round.
- Add `requires_data` coverage for Cloud9 Lotus attack plant-B/40–65s (computed numerator and `n`, target rate ≤10%), Cloud9 series `2843069`, and a data-resolved valid Sentinels series.
- Confirm missing processed data triggers the existing `run ingest first` skip behavior.

### ✓ Step 39: Document, self-review, and publish Phase 5
The Phase 5 implementation, verified test results, limitations, and self-review are recorded and published as `phase-5`.
- Update `docs/data-format.md` with rule definitions, inputs, eligibility, three-state semantics, and aggregate denominators; update `docs/build-log.md` with measured Cloud9 counts/rates, issues, and Junie model/review status.
- Run `cd backend && uv run pytest -q -s`, `sh scripts/check-no-data.sh`, the tracked prohibited-data scan, and whitespace checks; self-review against `AGENTS.md` §5 for invented evidence, silent fallbacks, test tuning, and unmet targets.
- Explicitly stage only intended files; commit `phase-5: adherence scorecard`, push `main`, tag/push `phase-5`, and confirm the remote tag without moving `phase-4` or `phase-4.1`. Stop on any push failure, then provide the fresh reviewer prompt and stop before Phase 6.

### ✓ Step 40: Close the Phase 5 review item in a separate cleanup commit
The reviewed target-site rule fails closed for both false and missing region-membership evidence, with the fresh review recorded.
- Update `backend/counterplay/stats/adherence.py` so `plant_site_in_region is not True` returns `not_applicable` for the target-site rule, matching `docs/data-format.md`.
- Add a regression for `plant_site_in_region=None` in `backend/tests/test_adherence.py` and run the focused test.
- Record Junie’s fresh Phase 5 review outcome in `docs/build-log.md`; commit this cleanup separately before Phase 6 implementation, without moving `phase-5`.

### ✓ Step 41: Build the FastAPI app factory, shared store, and non-analytics routes
The API can run without local processed data, report readiness, and serve typed listing and cached-map routes from injected or lifespan-loaded state.
- Add `create_app(store=None)` and a lifespan-managed `ApiDataStore` in `backend/counterplay/api/`; production startup loads the required processed tables and OOF predictions once, while an injected store bypasses disk reads.
- Add Pydantic v2 schemas, configurable CORS (Vite origin default), `/health`, `/teams`, `/series`, `/maps/{name}`, and `/maps/{name}/image`.
- Return not-ready health and clear 503 responses from data-dependent routes when processed inputs/OOF files are unavailable; test these paths and every route with synthetic injected frames.
- Resolve map assets only via `counterplay.maps` cached metadata and `minimap_path`; validate response schemas, CORS configuration, path safety, and 400/404/422/503 contracts.

### ✓ Step 42: Connect analytics routes to the existing Phase 3–5 services
Breakdown, stress-test, and adherence endpoints return typed results for Cloud9 and other teams using warm shared data.
- Add `/series/{id}/breakdown`, `/plan/stress-test`, and `/plan/adherence` routes delegating to `build_series_breakdown`, `validate_request`/`run_stress_test`, and `build_adherence_scorecard`.
- Supply exactly each service’s required preloaded frames, including both OOF prediction frames for breakdown and series chronology for stress-test; preserve selected-series cutoff and display-only markers.
- Map unknown resources to 404 and invalid request/domain combinations to 400 or 422 as specified; validate successful and failing response bodies.
- Add `requires_data` tests for Cloud9 demo output, dynamic Sentinels coverage across all four team-dependent routes, and warmed breakdown/stress-test responses each under 1.5 seconds; keep synthetic route/schema tests data-independent.

### ✓ Step 43: Document, self-review, and publish Phase 6
The API contract, Phase 5 cleanup, full validation and critical self-review are recorded; Phase 6 is pushed/tagged and ready for independent review.
- Add `docs/api.md` with endpoint methods/paths, request and response schemas, query/body examples, status codes, readiness behavior, CORS configuration and local OpenAPI URL; update `docs/build-log.md` with review/cleanup and Phase 6 results, limitations, and builder/reviewer model status.
- Run `cd backend && uv run pytest -q -s`, `sh scripts/check-no-data.sh`, tracked prohibited-data scan, and whitespace checks; self-review against every `AGENTS.md` §5 Phase 6 target and report any miss rather than tuning behavior.
- Explicitly stage only intended files; commit Phase 6 as `phase-6: api`, push `main`, create/push `phase-6`, and confirm the remote tag. Stop if a push fails; preserve `phase-5` and print the fresh Junie reviewer prompt scoped to `git diff phase-5..phase-6`.

### ✓ Step 44: Fix the Phase 6 review findings
The Phase 6 review is recorded, health exposes unreadable-input diagnostics, and the map-cache containment guard has direct adversarial coverage in a separate pushed cleanup commit; the `phase-6` tag remains unchanged.
- Record the clean Junie review of `71fa9086` and both accepted low-severity findings in `docs/build-log.md`.
- Add `load_errors` to `/health` readiness diagnostics and its typed schema/documentation; cover healthy, missing-input, and load-error responses.
- Add a direct `minimap_path()` test that supplies a known-map cache entry whose resolved image path escapes `data/maps/`, and assert the containment guard rejects it.
- Run focused tests and repository data/whitespace safeguards; explicitly stage only intended files, commit `phase-6: review fixes`, push `main`, and confirm `phase-6` did not move.

### ✓ Step 45: Prepare the Phase 8 plan on `ai-notes` and stop for approval
Branch `ai-notes` is based on the published review-fix `main`, and the Phase 8 plan was prepared and approved before implementation.
- Create `ai-notes` from the updated `main` only after Step 44 is committed and pushed.
- Proposed implementation: add a plain function-chain notes module that accepts JSON-serialized outputs from the Phase 3 breakdown, Phase 4 stress-test, or Phase 5 adherence service, drafts concise tactical notes, and validates every numeric claim against those exact computed inputs with documented display-rounding tolerance.
- Retry a rejected draft at most twice after the initial attempt; after the final attempt, remove each sentence containing an unverified number and never substitute fabricated notes. Keep the LLM client injectable for deterministic tests and load credentials/configuration only from environment variables.
- Add optional notes to only the three analytics response contracts. When no LLM key is configured—or note generation fails—omit the notes field without failing the analytics request; non-analytics endpoints remain unchanged.
- Add fake-LLM tests proving a made-up value triggers retry and is eventually removed, valid stats-grounded notes pass intact, and no-key breakdown/stress-test/adherence requests succeed with notes omitted.
- Document configuration and response behavior in `docs/api.md`; record Phase 8 builder/reviewer models, results, limitations, and self-review in `docs/build-log.md`. Run `cd backend && uv run pytest -q -s`, `sh scripts/check-no-data.sh`, tracked prohibited-data scan, and whitespace checks; self-review against every `AGENTS.md` §5 Phase 8 requirement. Keep all GRID/processed/prediction data untracked.
- After owner approval and successful validation, publish Phase 8 as a separate checkpoint on `ai-notes` with an explicit commit, push, and `phase-8` tag; preserve all earlier tags and stop on publication failure.
- Stop after presenting the plan and wait for explicit owner approval before any Phase 8 code changes.

### ✓ Step 46: Implement, verify, and publish Phase 8
Verified AI notes are optional, numerically grounded, timeout-bounded, tested, documented, and published on `ai-notes` as `phase-8`.
- Add an injectable plain-function-chain note generator for Phase 3–5 analytics, with up to two retries and sentence-level removal for unsupported numeric claims; handle decimal ratios and equivalent percentages using documented rounding tolerance, with strict fabricated-number regressions.
- Add a short timeout to live provider calls and make missing credentials/provider failures omit notes without failing analytics requests; preserve the Phase 6 warm response timing limits.
- Add optional notes only to breakdown, stress-test, and adherence response models; test valid grounded notes, fabricated claims/retries/removal, no-key omission, provider timeout/failure, and endpoint behavior.
- Document exact environment variables, numeric verification and rounding behavior, timeout, and optional response semantics in `docs/api.md`; record Phase 8 results, model/reviewer status, limitations, and self-review in `docs/build-log.md`.
- Run the full backend suite, no-data guard, tracked prohibited-data scan, and whitespace checks; self-review against `AGENTS.md` §5 Phase 8. Explicitly stage only intended files, commit Phase 8, push `ai-notes`, create/push `phase-8`, confirm the remote tag, preserve all earlier tags, and stop for fresh Junie review.

### ✓ Step 47: Fix Phase 8 numeric-verification review findings
The three accepted verifier findings are covered by focused regressions and published as `phase-8.1`, without moving `phase-8`.
- Extend numeric extraction to recognize scientific notation, exclude identifier/string values from numeric evidence, and apply half-unit rounding tolerance to integer-form claims; do not allow identifier values to validate arbitrary prose.
- Add focused tests for unsupported scientific notation, numeric-looking `series_id` prose, and rounded integer display claims; document the exact tolerance rule and add the Phase 8 review outcome to `docs/build-log.md`.
- Clarify that the `<1.5s` warm timing gate covers the deterministic/no-key API path, while live provider latency is bounded by the configured timeout but depends on the external provider.
- Run `cd backend && uv run pytest -q -s`, `sh scripts/check-no-data.sh`, the tracked prohibited-data scan, and whitespace checks; self-review the verifier for identifier leakage and unsupported numeric formats.
- Explicitly stage only intended files; commit `phase-8.1: review fixes`, push `ai-notes`, create/push `phase-8.1`, confirm the remote tag, and preserve `phase-8` unchanged before stopping for fresh Junie review.

### ✓ Step 48: Fix the Phase 8.1 numeric-token edge case and merge `ai-notes`
The numeric verifier recognizes leading-dot decimals and trailing-dot scientific notation, the review fix is documented and published on `ai-notes`, and the branch is merged into `main` without moving Phase 8 tags.
- Update the numeric-claim regex in `backend/counterplay/api/notes.py`; add regressions for `.5`, `.5e3`, and `1.e3`.
- Record the fresh Phase 8.1 review and accepted fix in `docs/build-log.md`.
- Run focused notes/API tests, `sh scripts/check-no-data.sh`, and whitespace checks; explicitly stage intended files and commit on `ai-notes`.
- Push `ai-notes`, merge it into `main`, and push `main`; preserve `phase-8` and `phase-8.1` tags.

### ✓ Step 49: Prepare the Phase 7 frontend plan and stop for approval
The Phase 7 plan is grounded in `AGENTS.md` §5 and `docs/api.md`; no frontend implementation begins before owner approval.
- **Baseline and branch:** `frontend/` is currently the Vite React/TypeScript scaffold with no API client, visualization libraries, or test setup. After approval, create/use branch `frontend` from updated `main` and keep implementation changes inside `frontend/` until the planned PR merge.
- **Shared shell and API client:** add a readable 1080p dark esports shell with navigation and reusable loading/error/empty states. Use a typed client configured by `VITE_API_BASE_URL` (local default `http://localhost:8000`), read `/health`, call documented endpoints, display `{code, detail}` errors, and show `missing_inputs`/`load_errors` when readiness is false or analytics returns `503`.
- **Series Breakdown page:** populate team and series selectors from `GET /teams` and `GET /series?team=...`; choose Cloud9 when present and series `2843069` only when it is in that team's returned list, otherwise fall back to an available series. Fetch `GET /series/{id}/breakdown?team=...`; show per-map expected/actual rounds, costliest rounds, first-kill rate/percentile, and render `notes` only when present. Keep the same flow valid for any team, including Sentinels.
- **Plan Stress-Test page:** populate team/opponent from `/teams`, maps from listed series, and sites plus the cached minimap from `GET /maps/{name}` and `/maps/{name}/image`. Provide side/site/optional timing/cutoff controls and Konva route/utility drawing; use minimap-image coordinates for display-only markers and label that they do not filter rounds. Render returned defender/kill `minimap_x`/`minimap_y` overlays and an observed-position heat layer, plus wins/n, Wilson interval, league comparison, low-sample/fallback callout, and optional notes.
- **Adherence Scorecard page:** select team, plan parameters, series, and optional map scope; submit the documented `POST /plan/adherence` body. Display all seven rules, adherence and met/missed win rates with their denominators, all three statuses including `not_applicable`, round evidence/drill-down, and optional notes.
- **Dependencies and checkpoints:** add only the UI/test dependencies needed for the specified React stack (Konva, Recharts, Tailwind/shadcn-style components, Vitest/component testing, and Playwright). Make a tested checkpoint commit per page; add Vitest coverage for reusable components and one Playwright real-API flow per page (load → select team → see computed results). Finish with `npm run build` free of TypeScript/build errors, the full frontend tests, and Phase 7 results/self-review in `docs/build-log.md`; publish the frontend branch and merge through a PR per repo workflow.
- Never commit GRID/processed data, embed computed Cloud9/NRG results, or show fabricated positions. No frontend code is to be written until explicit owner approval.

### ✓ Step 50: Build the shared frontend foundation and Series Breakdown
The first Phase 7 page uses typed live API data, selects valid team/series defaults, and is committed with focused component coverage.
- Create or use branch `frontend` from the updated `main`; keep application changes in `frontend/`.
- Add the shared typed API client, API base URL configuration, navigation/shell, dark responsive styling, and reusable loading/error/not-ready states.
- Implement Series Breakdown selectors, conditional Cloud9/`2843069` defaults, actual-versus-expected map chart, costliest rounds, first-kill rate/percentile, and optional notes.
- Add Vitest coverage for the shared API/UI behavior and the breakdown page; build and commit this page checkpoint before Step 51.

### ✓ Step 51: Implement the Plan Stress-Test page
The page submits only documented plan inputs and visualizes observed API coordinates and sample statistics.
- Add map/team/opponent/side/site/window/cutoff controls, Konva minimap drawing, clearly labelled display-only markers, and API-backed defender/kill overlays and heat layer.
- Show wins/n, Wilson interval, league baseline, low-sample/fallback state, and optional notes; add focused Vitest coverage and commit the page checkpoint.

### ✓ Step 52: Implement the Adherence Scorecard page
The page exposes the API's seven rule results, three-state denominators, and drill-down evidence for any listed team.
- Add team/plan/series selectors and the documented adherence request; render adherence and met/missed win rates with denominators, all round statuses, evidence drill-down, and optional notes.
- Add focused Vitest coverage and commit the page checkpoint.

### ✓ Step 53: Verify and publish Phase 7
All three pages work against the live API, the frontend test/build gates pass, and the branch is reviewed/merged per repository workflow.
- Add one Playwright real-API flow per page (load → select team → see computed results); run the complete Vitest and Playwright suites and `npm run build` with no TypeScript/build errors.
- Exercise backend readiness/503 and normal loading/error paths; verify no GRID/processed data or hard-coded match results are included.
- Record Phase 7 results, self-review, limitations, and builder/reviewer details in `docs/build-log.md`; explicitly stage intended files, push `frontend`, open/merge the PR, and publish the Phase 7 checkpoint without moving earlier tags.
- Stop after publication for the independent review.

### ✓ Step 54: Prepare the Phase 9 plan and stop for approval
Phase 9 scope and validation were documented and approved; implementation is authorized on `main` for the repo-side deliverables only.
- **Approved hosting:** Frontend on Vercel with `frontend/` as the root and SPA rewrites; backend as a portable Docker image suitable for Render, Railway, or Fly.io.
- **Approved artifact handling:** Never commit GRID, processed Parquet, or OOF artifacts or bake them into the image. Load processed tables and both OOF files at runtime from a mount/configurable `COUNTERPLAY_DATA_DIR`, defaulting to `data/processed`; document upload/mount steps without assuming a cloud-storage provider.
- **CI:** Add `.github/workflows/ci.yml` to run backend `uv run pytest` (including clean `requires_data` skips without `data/processed/`), `sh scripts/check-no-data.sh`, and the tracked `.zst/.jsonl/.parquet/.duckdb` scan, plus frontend `npm ci`, `npm test`, `npm run lint`, and `npm run build`.
- **Submission documentation:** Finalize `README.md` with the problem, features, local run instructions, GRID data/license note, JetBrains Air/Junie workflow, methodology summary, deployment instructions with a live-demo URL placeholder, and roadmap. Add `docs/methodology.md` covering map geometry/transforms, grouped OOF pre-round and monotonic in-round models, Wilson intervals and strict historical cutoffs, seven three-state adherence rules, and verified AI notes. Confirm the root `LICENSE` is MIT; do not replace it if already correct.
- **Validation and release boundary:** Run backend and frontend suites including E2E, the data/whitespace safeguards, CI-equivalent commands, and Docker build validation if Docker is available. Self-review against `AGENTS.md` §5 Phase 9, explicitly stage only intended files, commit and push `main`, and stop before creating/pushing `phase-9`; owner will confirm CI, deploy the live URL, and run the final Claude Opus review before tagging.
- **Approval gate:** Owner approved the concrete targets and repo-side implementation in the current request. No live deployment or phase tag is authorized in this checkpoint.

### ✓ Step 55: Implement Phase 9 repo-side deliverables
Portable deployment configuration, clean CI, and complete submission documentation are implemented on `main` without including private data or deploying the service.
- Add root `Dockerfile` and `.dockerignore` that build the API and exclude `data/grid`, `data/processed`, `.venv`, and `node_modules`; configure runtime loading through `COUNTERPLAY_DATA_DIR` (default `data/processed`).
- Add `frontend/vercel.json` SPA rewrites and Vercel build configuration using `VITE_API_BASE_URL`; add `.env.example` with safe placeholders and exact runtime artifact mount/upload instructions.
- Add CI for backend tests and data guards plus frontend install, unit, lint, and production-build jobs; verify `requires_data` tests skip with `run ingest first` when processed data is absent.
- Finalize `README.md`, add `docs/methodology.md`, update `docs/build-log.md`, and preserve the existing MIT license.
- Keep code/config/documentation changes separate from local `.idea` changes and all GRID/processed/OOF artifacts.

### ✓ Step 56: Verify, self-review, commit and push Phase 9 repo work
All requested checks and the critical Phase 9 self-review are reported; `main` is pushed and work stops before `phase-9` tagging.
- Run backend pytest, frontend unit/lint/build/E2E, CI-equivalent safeguards, tracked prohibited-data scan, whitespace checks, and Docker build validation if available; report unavailable tooling or any failures honestly.
- Review every `AGENTS.md` §5 Phase 9 target, runtime-only artifact handling, secret exclusion, CI behavior without data, and accidental data inclusion; update the build log with results and limitations.
- Explicitly stage intended files only, commit cleanly on `main`, push `origin main`, and verify remote `main`; do not create or push the `phase-9` tag.
- Stop after reporting commit, test evidence, and any follow-up needed for owner CI/deployment/review.

### ✓ Step 57: Close pre-deploy hardening findings
The Phase 9 repository checkpoint includes locked Docker dependencies, explicit map-cache configuration, a Docker health check and CI container smoke test; the update is pushed to `main` without a `phase-9` tag.
- Install the backend from `backend/uv.lock` with frozen, production-only dependencies; add a Docker `/health` check and `COUNTERPLAY_MAPS_DIR` default/override.
- Extend CI to build and run the image without processed data, asserting not-ready `/health` and successful `/maps/lotus`; raise the bounded LLM timeout default to 4 seconds and remove the unused Vite `hero.png` if unreferenced.
- Record the user-reported green CI run #1 on `883a790`, the clean final Claude Opus 5.5 review, and accepted hardening items in `docs/build-log.md`.
- Run backend and frontend verification, data and whitespace safeguards, review the final diff, commit and push `main`, and preserve the absence of the `phase-9` tag.

### ✓ Step 58: Add optional Hugging Face Spaces data provisioning
The Docker image can run on a Hugging Face Docker Space, optionally bootstrap private processed artifacts at startup, and upload them with a guarded CLI; local runs remain unchanged and no data is committed.
- Add a bootstrap helper invoked before Uvicorn which does nothing when `COUNTERPLAY_HF_DATASET_REPO` is unset, skips downloads when all required table/OOF Parquets exist, and otherwise fetches only required files using `HF_TOKEN` into writable `COUNTERPLAY_DATA_DIR`.
- Support Hugging Face Spaces' `PORT` (default 8000, Space metadata port 7860) without dropping the non-root runtime; create and own writable data/cache directories.
- Add `scripts/upload_processed_hf.py` using environment or cached Hugging Face credentials; create/verify the dataset repository is private before uploading only the expected processed artifacts.
- Document private Dataset + Docker Space + Vercel setup and secrets in `README.md` and `.env.example`; add mocked, no-network bootstrap and upload safety tests.
- Run backend tests, no-data/tracked-data/whitespace checks and available deployment validation; update the build log, explicitly stage intended files, commit and push `main`, and confirm no `phase-9` tag is created.

### ✓ Step 59: Close live UI polish findings before Phase 9
The audited frontend readout, evidence drill-down, demo defaults, and user-facing labels are corrected and pushed to `main` without creating the `phase-9` tag.
- Preserve computed stress-test results when display-only markers are added, edited, or cleared; render meaningful per-round evidence as readable key/value chips and omit empty evidence toggles.
- Default stress-test to available NRG/Lotus/Attack/B options and adherence to Lotus/B for Cloud9 series `2843069`, with safe available-option fallbacks.
- Update the browser title, remove internal phase labels, and replace backend column-name subtitles with plain-English rule descriptions.
- Add Vitest regressions, update `docs/build-log.md`, run frontend tests/lint/build and repository data/whitespace safeguards, explicitly stage only intended files, commit and push `main`, and leave all phase tags unchanged.

### ✓ Step 60: Polish adherence evidence and capture production screenshots
The trade-discipline deaths evidence reads clearly, and three verified 1440×900 screenshots show the live production pages.
- Format only `deaths` evidence values with a player name when available (otherwise `Player <id>`), rounded seconds, and `Traded`/`Untraded`; preserve other chip and empty-state formatting and add Vitest coverage.
- Capture live production screenshots for Breakdown, completed Stress-Test (Cloud9/NRG, Lotus, Attack, B), and Adherence (Cloud9 `2843069`, Lotus/B with evidence collapsed) under `docs/screenshots/`.

### ✓ Step 61: Finalize README and verify repository hygiene
The submission README features the live demo and screenshots, required methodology/deployment details are accurate, and the full test/data/security audit is clean.
- Update `README.md` with the live demo URL, screenshots/captions, hackathon problem/features, methodology/statistical safeguards, architecture, JetBrains tools, local setup, and YouTube placeholder.
- Inspect tracked JetBrains metadata for absolute machine paths or credentials; preserve unrelated local IDE edits, confirm root MIT license, and audit tracked/staged files for GRID, processed/OOF data, `.env`, or tokens.
- Run backend and frontend verification, no-data/data-file scans, secret scan, and whitespace checks; self-review changes against Phase 9 requirements.

### ✓ Step 62: Publish Phase 9 final submission checkpoint
The final submission changes are committed and pushed on `main`, and the annotated `phase-9` tag is published without moving earlier tags.
- Explicitly stage only intended screenshots, frontend changes, README/build-log, the safe frontend environment-ignore rules, the updated `.junie` plan/status history, and the safe `.air` workflow note; keep `.idea` at its portable committed state and exclude all secrets and data artifacts.
- Commit, push `main`, create and push annotated `phase-9`, verify remote branch/tag and final clean status, then report the commit, test counts, and publication result.

### ✓ Step 63: Add the Phase 9.1 AI workflow showcase
`AI_SHOWCASE.md` at the repository root gives a factual first-person account of Counterplay, the JetBrains workflow, and verified engineering practices.
- Describe the live demo and repository, the actual roles of PyCharm, Junie, and JetBrains Air, and the documented engineering safeguards without inventing results.
- State the verified backend/frontend test counts and point to the committed `.idea/`, `.junie/`, `.air/`, and `docs/build-log.md` workflow evidence.

### ✓ Step 64: Polish the submission README
The README has accurate judge-facing links, product descriptions, screenshots, architecture/methodology, local commands, and a GRID data-licence note.
- Verify screenshot filenames and every numerical or repository-path claim against tracked files and source.
- Add hero links for the live demo, YouTube placeholder, and `AI_SHOWCASE.md`; align the three coaching-loop descriptions with the live UI labels and measured outputs.
- Explain local setup/tests and explicitly state that raw GRID and processed Parquet artifacts are excluded from Git and stored privately.

### ✓ Step 65: Run pre-public safety audit and full verification
The complete backend and frontend test/build checks pass, and the tracked-file, secret, JetBrains metadata, and whitespace audits are clean.
- Verify no prohibited data, secret `.env`, token/key material, or `.idea/workspace.xml` is tracked or staged; confirm root MIT license and committed `.idea/`, `.junie/`, `.air/` contents.
- Run backend pytest, frontend Vitest and build, the no-data guard, tracked-data and secret scans, and whitespace checks; self-review the complete intended diff.

### ✓ Step 66: Publish Phase 9.1 without moving earlier tags
The intended changes are committed and pushed to `main`, and annotated `phase-9.1` points to that commit while `phase-9` remains unchanged.
- Record Phase 9.1 verification and self-review in `docs/build-log.md`; explicitly stage only intended files and commit with the requested message.
- Push `main`, create and push annotated tag `phase-9.1`, verify the remote branch/tag and clean status, and report hashes and audit/test results.