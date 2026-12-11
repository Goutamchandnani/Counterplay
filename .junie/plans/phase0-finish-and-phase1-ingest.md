---
sessionId: session-261211-134815-4fgg
---

# Requirements

### Overview & Goals
Close the Phase 1 review checkpoint, then implement **Phase 2: maps and coordinates**. The map cache and site geometry must support the shared `game_to_minimap(x, y, map)` behavior, named-site validation, accurate plant-site assignment, and reviewable map overlays.

The builder is Junie; the Phase 1 reviewer was Claude Opus 5.5. Record the review and subsequent phase checkpoints in `docs/build-log.md`.

### Scope
**In scope**
- Tag commit `15aab98978d59004eaf79193e44e373d74c7ec66` as `phase-1.1` and push the tag without moving the original `phase-1` tag.
- Record the clean Claude Opus 5.5 review and `.1` follow-up-tag policy in `docs/build-log.md`.
- Fetch Valorant API map metadata and minimap images once through an explicit script; commit the public cache in `data/maps/`.
- Store reviewable named site-region JSON per map under `data/maps/`, consumed by the same map service used by ingest, tests, and debug rendering.
- Implement `game_to_minimap(x, y, map)`, named-site assignment, debug PNGs, and coverage targets on maps with at least 100 plants: at least 95% containment; geometry-null rate under 2%. Report missing-position rates without gating them, and list smaller maps without failing the phase.
- Re-run the full ingest and report whether planter-missing fallback paths occur in real data.

**Out of scope**
- Phase 3 models, breakdown statistics, API, frontend, or any later phase.
- Any GRID match data, raw plant coordinates, or processed Parquet in Git; only public map assets and reviewable map geometry belong in the committed cache.

### Functional Requirements
- `scripts/fetch_maps.py` is the only network-fetching workflow and stores the Valorant API response and minimap images in `data/maps/`. Ingest, tests, and CI use the committed cache and never call the network.
- Store a reviewable site-region JSON per map under `data/maps/`; it is the single geometry source for site assignment, containment tests, and debug rendering. Document callout/site-radius rules and coordinate conventions.
- `backend/counterplay/maps.py` exposes `game_to_minimap(x, y, map)` using the cached axis-swapped transform (`minimap_x=(game_y*xMultiplier+xScalarToAdd)*width`, `minimap_y=(game_x*yMultiplier+yScalarToAdd)*height`), plus deterministic named-region containment and assignment helpers.
- For maps with at least 100 plants, at least 95% of positioned plants fall inside a named site region and `geometry_null_rate` (position exists, no site assigned) is below 2%; report `missing_position_rate` separately without gating it. List smaller maps without failing the phase. Remove `xfail(strict=True)` only if the geometry-null target passes.
- Before implementation edits, diagnose Bind/Icebox nulls as no-position versus positioned-outside-regions and explain why snapshot-planter fallback has zero real rows, including time-window and player-ID matching. Position resolution order: plant-event planter position; planter position from nearest snapshot within ±5 seconds; defuser position at defuse start/event; spike location on detonation/defuse events if present; existing attacker centroid. Record source and confidence for each path. A centroid only yields a site if inside a region or within 300 game units; otherwise source is `centroid_rejected` and site is null. Report rejected-centroid counts per map.
- Report full-ingest counts for every position source and unresolved positions. If a fallback never occurs in real data, explicitly report zero rather than manufacturing examples or weakening its rule.
- Generate one local debug PNG per competitive map in `docs/debug/`, displaying its cached minimap, named site regions, and transformed plant locations; do not commit these GRID-derived overlays.
- Preserve the Phase 1 data checks and safeguards; do not commit GRID events, supplements, raw plant coordinates, or processed Parquet.
- Do not move published phase tags; post-review fixes use a `.1` tag.

### Non-Functional Requirements
- No network access is required for ingest, tests, or debug rendering after the explicit cache-fetch step.
- Commit only public map assets and region geometry; keep GRID data, processed outputs, and GRID-derived debug overlays out of Git. Ignore `docs/debug/*.png` and verify with the tracked-data scan.
- Preserve the repository's explicit staging and no-history-rewrite conventions.

# Technical Design

### Current Implementation
- `backend/counterplay/config.py:data_dir()` resolves the GRID source from `STL_DATA_DIR`; Phase 1 ingestion lives in `backend/counterplay/ingest/` and writes seven Parquet tables through `ingest/run.py`.
- The shared `counterplay.maps` service, API cache, site-region JSON, ingest integration, cached-map tests, and local debug renderer are implemented. The current full-ingest run reports 29,031 `planter_event`, 0 `snapshot_attacker_centroid`, 295 `alive_attacker_centroid`, and 249 unresolved positions; Bind and Icebox geometry-null misses remain under investigation.
- `backend/tests/test_ingest_site_inference.py` covers existing fallback branches synthetically, but tests must be extended for the ±5-second planter snapshot, defuser, spike location, and centroid rejection. `backend/tests/test_ingest_data.py` still has a strict xfail; its gate must become geometry-null rate, not missing-position rate.
- The Phase 1 review is clean: Claude Opus 5.5 reported 24 passed, 1 expected failure, no committed match data or hard-coded results, and the documented Bind/Icebox null-rate miss.

### Key Decisions
- **Explicit local cache:** `scripts/fetch_maps.py` is the only network-fetching workflow. Commit the public API JSON and minimap images; ingestion, tests, and CI use local files only.
- **Shared geometry source:** a backend map service loads transforms and per-map region JSON. `ingest/run.py`, containment tests, and debug rendering all consume that same geometry.
- **Reviewable regions:** combine public API callouts with map-specific plant-position clusters to associate and calibrate named site regions. Validate on held-out series as well as the full dataset; commit only the final region geometry, never raw plant coordinates or event-derived datasets.
- **Position evidence before geometry:** diagnose missing coordinates and snapshot lookup behavior before edits; keep the approved fallback ordering, record confidence, and never fabricate coordinates or relax the cohesion thresholds. Do not tune regions to conceal missing positions.
- **Separated quality gates:** compute geometry-null and missing-position rates independently. Only the former gates maps with at least 100 plants; centroid rejection remains visible by map.

### Proposed Changes
- Add `scripts/fetch_maps.py` to fetch the Valorant API maps response and minimap images into `data/maps/`; fail clearly on HTTP/schema errors and never invoke the script implicitly.
- Add `backend/counterplay/maps.py` to load cached metadata and site-region JSON, normalize map names, expose `game_to_minimap(x, y, map)`, and provide deterministic region containment and assignment helpers.
- Add one reviewable site-region JSON per map under `data/maps/site-regions/`, including named labels, geometry calibrated from API callouts and plant clusters, source/radius details, and coordinate conventions. Do not include source plant points.
- Diagnose Bind/Icebox data first, then extend `backend/counterplay/ingest/parse.py` with the approved ordered position fallbacks and source/confidence telemetry; reject centroid-derived sites outside/over 300 units from a region. Do not tune geometry to address missing coordinates.
- If validation proves necessary, widen only Icebox A/B and Bind B to encompass the identified nearby clusters; retain simple shapes and accept edits only if every held-out containment test still passes.
- Update computed tests and reporting to split geometry-null from missing-position rates and report centroid rejections per map.
- Add deterministic debug rendering to produce local, untracked `docs/debug/{map}.png` files with the cached minimap, named regions, and transformed plant locations. Ignore these GRID-derived overlays; add Pillow as a development dependency if needed.
- Update `docs/data-format.md` with the map transform, region method, and full-data fallback counts; update `docs/build-log.md` with the review outcome and Phase 2 results.

### Architecture Diagram
The explicit fetch populates the committed public cache; the shared map service supplies transforms and site geometry to ingest, tests, and local debug rendering.
```mermaid
graph LR
API[Valorant API] --> FETCH[scripts/fetch_maps.py]
FETCH --> CACHE[data/maps cache]
CACHE --> MAPS[counterplay.maps]
MAPS --> INGEST[ingest.run]
INGEST --> TABLES[Processed Parquet]
MAPS --> TESTS[Offline tests]
MAPS --> DEBUG[Local docs/debug PNGs]
```

### File Structure
```
scripts/fetch_maps.py                                  (new; explicit cache fetch)
backend/counterplay/maps.py                            (new; cached transforms and site geometry)
backend/counterplay/ingest/run.py                       (modify; named-site assignment and diagnostics)
backend/tests/test_maps.py                             (new; cached transforms and regions)
backend/tests/test_ingest_site_inference.py            (extend; shared map integration as applicable)
backend/tests/test_ingest_data.py                      (modify; containment, null rates, fallback report)
data/maps/valorant-api-maps.json                       (new; public source cache)
data/maps/minimaps/*                                   (new; public minimap images)
data/maps/site-regions/*.json                          (new; reviewable region definitions)
docs/debug/*.png                                       (generated locally; GRID-derived, not committed)
docs/data-format.md, docs/build-log.md                 (modify; method, review and results)
.gitignore                                              (modify; ignore generated debug PNGs)
backend/pyproject.toml                                 (modify if Pillow is needed)
```

### Risks
- **Callouts may not encode site boundaries directly.** Use plant clusters to associate callouts and calibrate geometry, validate on held-out series, visualize every map, and report any failure to meet coverage honestly.
- **Map names or coordinate conventions may differ across sources.** Normalize names explicitly and test callout landmarks through `game_to_minimap` against cached image bounds.
- **Missing positions may persist despite the ordered fallbacks.** Preserve evidence; gate only geometry-null rates for qualifying maps and report missing-position rates and rejected centroids separately.
- **Cache artifacts could accidentally include GRID-derived content.** Keep raw plant coordinates and processed outputs out of `data/maps/`; run no-data and tracked-file scans.

# Testing

### Validation Approach
- Test transforms, region loading, and site assignment using committed `data/maps/` files only; prohibit network access from ingest and tests.
- Run a fresh full ingest against the local GRID checkout and the complete backend suite against the regenerated Parquet tables.
- Render a debug image for every competitive map represented in the games table and inspect region/plant alignment.
- Before publishing, run `cd backend && uv run pytest`, `sh scripts/check-no-data.sh`, the tracked-data scan, and `git diff --cached --check`.

### Key Scenarios
- Before code changes, report per-map no-position and positioned-outside-region counts for Bind/Icebox, plus why the snapshot-planter path resolved zero rows (time window and player-ID matching).
- Test all new fallback paths and centroid rejection. Nearest snapshot selection is within ±5 seconds; defuser/spike event evidence is used only when available; the attacker-centroid rule is not weakened.
- `game_to_minimap(x, y, map)` maps every cached callout within the correct minimap bounds for every competitive map; Ascent A Site maps within 10 pixels of `(358, 146)`.
- Computed plant containment is at least 95% per competitive map using committed site-region JSON, with a series-held-out report. Any proposed region edits for Icebox A/B or Bind B must preserve every held-out containment pass.
- `geometry_null_rate` is below 2% for each map with at least 100 plants; `missing_position_rate` is reported but not gated. Remove the strict xfail only after geometry-null passes.
- Full-ingest counts cover all position sources, unresolved positions, and `centroid_rejected`, by map; report zero counts explicitly if a path never occurs.
- Existing Phase 1 tests remain green: 857 series, valid-game round integrity, Cloud9's 2 Corrode wins, NRG's 14/15 first kills, and the snapshot allowance.
- `docs/debug/` has one overlay PNG per competitive map and no GRID events or processed data are tracked.

### Edge Cases
- Missing/invalid cache entries, unknown map aliases, and transforms outside minimap bounds.
- Plants with null coordinates, near-equal site distances, or positions outside every region.
- Missing planter snapshot positions, dispersed alive attackers, and absent alive-attacker coordinates.
- Ingest and tests run without network access.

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

### * Step 16: Implement and validate the in-round model
Implement the in-round model from players alive per side, time, planted state, and time since plant, using only evidence available at each prediction time.
- Extend ingest to preserve the round-start active roster, timestamped kill and revival transitions (including `player-selfrevived-player`), and the terminal `team-won-round` time; use the pre-round model at round start, then sample observed kill/revival/plant state changes strictly before the outcome, using only events at or before each sample time.
- Use five-fold `GroupKFold` by game; save OOF predictions and evaluate accuracy ≥0.75, log-loss ≤0.46 and better than the base-rate log-loss.
- Use a model with monotonic constraints on attacker/defender players alive so the attacker-alive monotonicity requirement holds by construction; test the constraints and no game leakage, and test 10-bin calibration (mean absolute predicted/observed gap ≤0.07). Do not tune thresholds or hard-code results to satisfy tests.
- Commit this model checkpoint separately and document any unmet metric honestly.

###   Step 17: Implement Series Breakdown statistics
Build breakdown outputs for actual and expected rounds per map, costliest rounds, first-kill rates, and league percentiles computed over every team-series.
- Add tests for the full team-series percentile population, percentile bounds, perspective changes, and costliest-round ordering.
- Validate series `2843069` from Cloud9's perspective: Corrode expected wins 4.5–8.5 with actual 2; total actual 25 and expected 27–34. Explain any miss without changing tests to force a pass.
- Commit the breakdown checkpoint separately and document the feature, model, and metric definitions.

###   Step 18: Self-review, verify, and publish Phase 3
Before tagging, reread `AGENTS.md` §5 Phase 3 and critically self-review leakage, hard-coded/tuned values, silent fallbacks, untested paths, and assumptions against the verified data. Record findings, fixes, uncertainties, every target result, and builder/reviewer model information in `docs/build-log.md`.
- Run the full backend test suite and verify all Phase 3 targets; report any misses and their evidence honestly.
- Run the repository's no-data and tracked-data scans plus whitespace checks; stage only intended files, commit the review/report, and push the branch.
- Create and push `phase-3` without moving prior tags; confirm the remote tag points to the intended commit. Stop on any push failure.
- Print a ready-to-paste independent reviewer prompt for Claude Opus 5.5 and stop before Phase 4.
