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
