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
- **Reviewed by:** Claude Opus 5.5 in a second Air session; the review of commit `15aab98978d59004eaf79193e44e373d74c7ec66` was clean.
- **Owner decisions:** Infer `plant_site` from the planter event position, with the approved 1,500-unit snapshot-centroid and 2,000-unit alive-attacker fallbacks; mark inferred values and confidence, leave ambiguous sites null, and report per-map null counts.
- **Did:** Sparse-checked out GRID `val`, `val-ability-supplements`, and `meta` beside the project; documented the observed feed in `docs/data-format.md`; implemented streaming session tracking, event parsing, supplement joins, provisional per-map plant-site clusters, bounded parallel ingestion, and the seven Parquet tables. GRID files and processed Parquet remain untracked and uncommitted.
- **Verification:** `cd backend && uv run pytest -s` passed (21 tests). Full ingest: 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 290,310 plant-snapshot rows, and 85,138 economy rows; 272.07 seconds. Processed data is 143.60 MiB by CLI and 153M by `du -sh`. Zero valid-game round-integrity errors; Cloud9 won 2 Corrode rounds and NRG had 14/15 first kills; all 29,031 planted rounds have 10 snapshot rows.
- **Problems or targets missed:** GRID has 29 valid-session unscored/canceled round IDs; these were excluded from valid-game rows and scored rounds renumbered consecutively while preserving source IDs. Inactive substitutes and repeated plant snapshots were filtered/deduplicated. Inferred plant-site nulls were 0–0.55% by map (Bind: 10/1,818); no Phase 1 targets missed. Named site-region validation (≥95%) remains for Phase 2.

### Phase 1 review fixes

- **Reviewed by:** Claude Opus 5.5. Accepted findings: team-level plant events were omitted; GRID first-kill flags could duplicate; valid winnerless rounds were dropped without a count; series `2855902` has no game rows; weapon/cast/win-condition gaps were not reported.
- **Did:** Recognized `team-completed-plantBomb`; merged missing plant-time side/alive/participation fields from the round-start roster and preceding kill events without copying stale positions; marked bomb-outcome/defuse rounds planted; selected one canonical first kill per kill-bearing round by earliest envelope `occurredAt` (feed order breaks ties), retaining `grid_first_kill`; added per-game dropped-round counts and data-quality diagnostics. Documented event semantics and fallback limits in `docs/data-format.md`.
- **Verification:** Fresh full ingest produced 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 295,670 plant-snapshot rows, and 85,138 economy rows in 276.70 seconds (144.03 MiB by CLI; 153M by `du -sh`). `uv run --project backend pytest -s`: 24 passed, 1 failed because the computed per-map plant-site null-rate target remains unmet on Bind and Icebox; all plant/defuse consistency checks pass, and 8/29,575 planted rounds have a missing or non-10-player snapshot (within the 1% allowance). Cloud9 won 2 Corrode rounds; NRG had 14/15 first kills. No threshold was relaxed.
- **Reported data quality:** 29 valid-session unscored rounds dropped and 262 scored rounds renumbered; series `2855902` has no game rows. Six valid-round groups had duplicate raw GRID `firstKill` flags; 20 valid rounds had no kill events. Other observed gaps: 10,992 kills without weapons; 118,322 casts without round numbers; 113,918 casts unmatched to GRID events; 13 rounds without win conditions (all in invalid sessions).
- **Plant-site nulls by map:** Abyss 2/854 (0.23%); Ascent 8/2,417 (0.33%); Bind 68/1,955 (3.48%); Breeze 0/1,122 (0%); Corrode 2/1,251 (0.16%); Fracture 0/1,275 (0%); Haven 7/6,074 (0.12%); Icebox 117/1,869 (6.26%); Lotus 29/5,018 (0.58%); Pearl 2/2,567 (0.08%); Split 3/3,146 (0.10%); Summit 0/48 (0%); Sunset 12/1,979 (0.61%). Bind's 66 plant-event nulls and Icebox's 115 plant-event nulls have alive attackers outside the approved 2,000-unit cohesion radius; two Bind and one Icebox plant have no plant event, and one additional Icebox position is cluster-ambiguous. These remain null rather than receiving invented sites; the <2% per-map target is missed on Bind and Icebox.

### Phase 1 null-rate disposition

- **Owner decision:** Keep the computed under-2% per-map check, marking it `xfail(strict=True)` with reason `Bind 3.48% / Icebox 6.26% null from 2,000-unit cohesion rule; fixed by Phase 2 site regions`.
- **Did:** Preserved the original assertions and reporting; the strict xfail makes an unexpected pass fail the suite until Phase 2 removes the marker.
- **Phase 2 exit criterion:** On maps with at least 100 plants, plant-site null rate under 2% and named-site containment at least 95%, with the xfail removed after all qualifying maps pass. List maps with fewer than 100 plants without failing the phase.
- **Verification:** `uv run --project backend pytest -q -s` passed (24 passed, 1 xfailed in 6.51s); the expected failure reported Bind at 68/1,955 (3.48%) and Icebox at 117/1,869 (6.26%). `sh scripts/check-no-data.sh`, the tracked-data scan, and `git diff --check` passed.
- **Workspace:** Restored the tracked `.idea/vcs.xml` configuration from `HEAD` as requested.

### Phase 1.1 review checkpoint

- **Reviewed by:** Claude Opus 5.5, a different model from the Junie (`gpt-6-luna`) builder, against `AGENTS.md` at commit `15aab98978d59004eaf79193e44e373d74c7ec66`.
- **Review result:** Clean. `cd backend && uv run pytest` reported 24 passed and 1 expected failure; the tracked-data scan found no `.zst`, `.jsonl`, `.parquet`, or `.duckdb` files. No hard-coded or faked results were found. Phase 1's core targets passed; Bind (3.48%) and Icebox (6.26%) remain documented null-rate misses for Phase 2.
- **Tag policy:** The original published `phase-1` tag remains unchanged. This reviewed follow-up is tagged `phase-1.1`; subsequent post-review fixes use a `.1` follow-up tag rather than moving a published phase tag.

## Phase 2 — maps and coordinates

- **Asked:** Cache Valorant API map metadata/minimaps, implement the shared transform and named-site geometry, meet coverage targets on maps with at least 100 plants, report smaller maps without gating, diagnose Bind/Icebox position gaps, and implement evidence-based ordered fallbacks.
- **Built by:** Junie (`gpt-6-luna`). **Reviewed by:** Claude Opus 5.5 after publication; review found no hard-coded/faked results or committed GRID/processed data.
- **Owner decisions:** Use the axis-swapped API transform `minimap_x=(game_y*xMultiplier+xScalarToAdd)*width`, `minimap_y=(game_x*yMultiplier+yScalarToAdd)*height`; retain deterministic near-tie handling and centroid rejection; widen only Bind B and Icebox A after held-out validation; leave Icebox B unchanged.
- **Did:** Added explicit `scripts/fetch_maps.py`, cached public map metadata/minimaps and 13 reviewable site-region JSON files, implemented the shared `counterplay.maps` service, integrated it with ingest, added ordered position-source telemetry and an offline debug renderer, and ignored `docs/debug/*.png`. Positioned plants outside all circles now have `plant_site_in_region=false` and `plant_site_source=nearest_outside_region`, except rejected centroids; their site labels remain unchanged.
- **Geometry and coverage:** Bind B radius changed from 1,200 to 1,250 game units to include a compact four-plant-event cluster toward Hookah. Icebox A changed from 1,632 to 2,070 to include a 14-point cluster left of A (9 planter-event, 4 defuser, 1 centroid estimates); held-out containment remains 99.71%. Icebox B stayed unchanged because its six exterior points were all centroid estimates. Final Bind containment is 97.29% (held-out 98.48%); its `tie_or_missing_null_rate` is 17/1,917 (0.89%). Icebox containment is 99.61% (held-out 99.71%); its `tie_or_missing_null_rate` is 5/1,815 (0.28%). Every map with at least 100 plants passes the tie-or-missing-null target; held-out containment ≥95% is the real geometry gate, with all-data containment also checked as a sanity bound. Summit's 48 plants are reported, not gated. Lowest held-out containment is Ascent at 95.25%.
- **Position limitations:** Final source counts across 29,575 planted rounds: `planter_event=29,031`, `snapshot_planter=0`, `defuser_start=294`, `defuser_event=0`, `spike_event=0`, `alive_attacker_centroid=113`, and `unresolved=137`. Eighty-nine plant events (36 Bind, 53 Icebox) use a team ID instead of a player ID; each has a full snapshot within ±5 seconds, but the team ID matches no player in it, so snapshot-planter lookup cannot resolve them. These account for 36 of Bind's 38 and 53 of Icebox's 54 missing positions; rates are Bind 1.94% and Icebox 2.89% (reported, not gated). Three other Bind/Icebox missing-position rows have no plant event. Fourteen centroid estimates were rejected (`Bind=6`, `Icebox=5`, `Lotus=2`, `Sunset=1`). Thirty-five Bind and two Icebox positioned plants outside every circle retain their nearest-site labels and now carry `plant_site_source=nearest_outside_region` and `plant_site_in_region=false`. A possible future fix—not implemented—is matching the attacker closest to the plant in the ±5-second snapshot.
- **Full-ingest verification:** 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 295,670 plant-snapshot rows, and 85,138 economy rows; 345.06 seconds and 144.21 MiB. Both ingest time and processed-size targets passed. The snapshot-planter path remains zero in real data; the positionless rate is not gated.
- **Tests and safeguards:** `uv run --project backend pytest -q -s` passed (38 passed in 6.64s). The complete computed report confirms per-map containment, tie-or-missing-null and missing-position rates; Summit is reported without gating. Bind/Icebox overlays were regenerated locally and are ignored. No GRID-derived overlay or processed match data is committed.
- **Status:** Phase 2 is published at `f2f6984`; remote `phase-2` points to that commit, and the original `phase-1` tag remains unchanged. Post-review fixes use the separate `phase-2.1` checkpoint.

### Phase 2.1 review fixes

- **Review:** Claude Opus 5.5 reviewed commit `f2f6984` (tag `phase-2`) against `AGENTS.md`. Its run reported 38 tests passed, no hard-coded/faked results, and no committed match or processed data. The review found the implementation sound; accepted follow-ups were a reproducible region fitter, explicit outside-region metadata, clearer naming for the site-null metric, a more readable containment report, and cleanup of `.DS_Store` / IDE module state. The missing remote `phase-2` tag was published and verified without moving it.
- **Accepted fixes:** Added `scripts/fit_site_regions.py` and a deterministic regeneration test (`a7a781d`); added `plant_site_in_region` and `plant_site_source=nearest_outside_region` while keeping site labels unchanged (`5a04e48`); renamed the site-null metric to `tie_or_missing_null_rate` and documented held-out containment as the real geometry gate (`fc36fc7`). The containment-report formatting (`5a2b456`), `.DS_Store` ignore rule (`3acdd7a`), and tracked IDE module rename/list (`38797f4`) were each committed separately.
- **Refit method:** The script reads only local processed Parquet and the committed Valorant API cache. It fits valid-session plant positions excluding held-out series where `int(SHA-256(series_id)[:8], 16) % 5 == 0`, clusters training positions with deterministic `DBSCAN(eps=1500, min_samples=1)`, matches distinct clusters to API Site callouts by minimum total center distance, and calculates `max(1200, 1.12 × training p95)` radii. Non-anchor centers and calculated radii use one-decimal rounding; Bind/Icebox retain exact API callout anchors, Bind B remains 1,250, Icebox A remains 2,070, and Icebox B remains 2,040 without widening. The regeneration test checks byte-identical repeated fits against committed JSON.
- **Old → refit centers** (game-space x/y, rounded to one decimal; Bind/Icebox callout anchors are unchanged):

  | Map | Site | Phase 2 center | Phase 2.1 center |
  |---|---|---:|---:|
  | Abyss | A | `[4668.6, -472.4]` | `[4669.2, -474.9]` |
  | Ascent | A | `[5677.9, -7044.2]` | `[5680.2, -7045.6]` |
  | Ascent | B | `[-3615.3, -7263.0]` | `[-3616.4, -7263.1]` |
  | Corrode | A | `[4112.5, -2274.4]` | `[4107.9, -2275.1]` |
  | Haven | B | `[1815.1, -9064.0]` | `[1815.0, -9064.2]` |
  | Haven | C | `[-2516.8, -9198.0]` | `[-2516.7, -9197.7]` |
  | Lotus | A | `[7696.6, 5980.4]` | `[7697.6, 5982.8]` |
  | Lotus | B | `[6690.3, 212.1]` | `[6690.2, 212.0]` |
  | Lotus | C | `[6229.8, -4813.7]` | `[6229.8, -4812.9]` |
  | Pearl | B | `[6575.2, -4115.1]` | `[6574.3, -4115.1]` |
  | Sunset | A | `[2111.4, 3934.7]` | `[2112.8, 3934.0]` |
  | Sunset | B | `[862.8, -4621.9]` | `[866.7, -4621.7]` |

- **Containment caution:** The fresh refit report still places Ascent at 361/379 held-out plants (95.25%), the lowest qualifying-map result and only 0.25 percentage points above threshold. This is fragile; Phase 3 must not treat it as comfortably clear. No radii were adjusted to rescue the held-out score.
- **Final verification:** Fresh full ingest processed 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 295,670 plant-snapshot rows, and 85,138 economy rows in 351.37 seconds (144.33 MiB). Position sources were `planter_event=29,031`, `snapshot_planter=0`, `defuser_start=294`, `defuser_event=0`, `spike_event=0`, `alive_attacker_centroid=113`, and `unresolved=137`; 14 centroid estimates were rejected. `uv run --project backend pytest -q -s` passed (39 tests in 6.96s); both explicit fitter runs matched the committed region JSON byte-for-byte. Data-file, tracked-data, and whitespace safeguards passed.

  | Map | Plants | All-data containment | Held-out containment |
  |---|---:|---:|---:|
  | Abyss | 854 | 851/853 (99.77%) | 120/122 (98.36%) |
  | Ascent | 2,417 | 2,341/2,412 (97.06%) | 361/379 (95.25%) |
  | Bind | 1,955 | 1,865/1,917 (97.29%) | 259/263 (98.48%) |
  | Breeze | 1,122 | 1,122/1,122 (100.00%) | 129/129 (100.00%) |
  | Corrode | 1,251 | 1,248/1,250 (99.84%) | 99/99 (100.00%) |
  | Fracture | 1,275 | 1,275/1,275 (100.00%) | 230/230 (100.00%) |
  | Haven | 6,074 | 6,029/6,068 (99.36%) | 997/1,004 (99.30%) |
  | Icebox | 1,869 | 1,808/1,815 (99.61%) | 338/339 (99.71%) |
  | Lotus | 5,018 | 4,956/5,000 (99.12%) | 810/818 (99.02%) |
  | Pearl | 2,567 | 2,563/2,565 (99.92%) | 527/528 (99.81%) |
  | Split | 3,146 | 3,055/3,143 (97.20%) | 538/552 (97.46%) |
  | Summit | 48 | 48/48 (100.00%) | no held-out plants (not gated) |
  | Sunset | 1,979 | 1,962/1,970 (99.59%) | 272/273 (99.63%) |

## Phase 3 — win-chance model and Series Breakdown

- **Asked:** Begin Phase 3 after Phase 2.1 review, with a pre-round and in-round win-chance model, OOF predictions grouped by game, Series Breakdown statistics, and an independent pre-tag self-review. Owner additions require a `requires_data` marker for tests needing processed tables, OOF-only pre-round probabilities for expected rounds, and a model with player-alive monotonic constraints.
- **Built by:** Junie (`gpt-6-luna`). **Reviewed by:** Pending Claude Opus 5.5 after the phase checkpoint.
- **Data audit:** Current local processed tables contain 857 series, 2,081 games, 42,569 rounds, 297,648 kills, and 85,138 economy rows. The valid cohort has 1,983 games and 40,595 scored rounds; every valid round has a winner and exactly two complete round-start economy rows, yielding 81,190 team-round pre-round examples. Previous scores can be reconstructed from earlier scored-round winners without using final scores. Valid rounds have 284,092 timestamped kills (no missing `t_s`, range 0–100); all 28,215 planted rounds have plant times and exactly 10 plant-snapshot rows.
- **Data limitation and contract:** Repeat victims occur in 497 game-round-victim groups (481 rounds in 205 series). A targeted raw-feed inspection in series `2748745` found `player-selfrevived-player` with an explicit alive state between deaths; kill-only counts therefore cannot represent alive players. The Phase 3 ingest now retains round-start rosters, timestamped death/revival transitions, and terminal-event time. A valid-session scan found 405,950 active roster rows (five per side in every valid scored round) and 284,853 ordered events (284,092 deaths, 761 confirmed revivals). All 284,853 event timestamps and 28,215 plant timestamps use `occurredAt`; 40,591 of 40,595 terminal timestamps use `occurredAt`, four are unavailable, and the game-clock fallback count is zero. The verified feature/target/fold/baseline contract is in `docs/data-format.md`; no feature or label is inferred from final game results.
- **Testing infrastructure:** Registered and applied `requires_data` to the processed-table checks and site-region fitter regeneration test. Collection skips marked tests with `run ingest first` when processed tables are missing; independent tests continue to run.
- **Pre-round model:** Added `counterplay.models.pre_round` to build paired team-round examples from side, complete round-start economy, and prior-round score only. It rejects missing economic inputs and derives the target from that round's winner without adding outcome fields to the feature set. Five-fold `GroupKFold` by game produced 81,190 OOF probabilities across 1,983 games; accuracy is 0.6257, log-loss 0.6265, and fold-training base-rate log-loss 0.6931. From those OOF probabilities, Cloud9 series `2843069` expected rounds are 6.27 on Corrode (actual 2) and 31.86 total (actual 25), meeting the specified ranges.
- **In-round model:** Added `counterplay.models.in_round` with strictly as-of-time player-state reconstruction, five-fold `GroupKFold` by game, and `HistGradientBoostingClassifier` monotonic constraints `(1, -1, 0, 0, 0)` for attackers alive, defenders alive, time, planted, and time since plant. The pre-round model supplies the initial estimate; in-round examples occur at observed kill/revival/plant state changes. OOF evaluation covers 270,777 observations over 1,983 games: accuracy **0.7910**, log-loss **0.4290**, base-rate log-loss **0.6931**, and mean 10-bin calibration gap **0.0040**; all targets pass. The model's monotonic direction is enforced in the estimator and tested over synthetic count grids.
- **In-round exclusions and review:** The strict builder includes 38,968 of 40,595 valid rounds and reports 1,610 plant times after the outcome, 2 plants whose source sequence follows `team-won-round`, 4 missing terminal times, 2 player-event sequence/time inversions, 1 event sequenced before but timestamped after the outcome, 1 death without confirmed revival, and 7 rounds without an observed in-round transition. One source inversion has `team-won-round` before a subsequent plant event; contradictory rows are excluded, not reordered. Equal-time player events are checked for ordering but omitted at the terminal boundary. Time-source counts are explicit; the game-clock fallback was not used in real data.
- **Fresh ingest:** 857 series processed in **387.31 seconds**; nine tables total **158.77 MiB**. Table rows: 857 series, 2,081 games, 42,569 rounds, 297,648 kills, 1,516,719 casts, 295,670 plant snapshots, 85,138 economy, 426,926 round-start roster, and 298,450 player events. Plant-position counts remain planter event 29,031, snapshot planter 0, defuser start 294, defuser event 0, spike event 0, alive-attacker centroid 113, unresolved 137.
- **Verification and status:** `cd backend && uv run pytest -q -s` passed: **63 passed in 21.82 seconds**, no warnings. Pre-round and in-round OOF Parquet files were regenerated under ignored `data/processed/models/`. Data audit, both models, and Series Breakdown are complete; Phase 3 self-review and publication safeguards are next.

### Series Breakdown checkpoint

- **Built:** `counterplay.stats.breakdown` calculates per-map actual/expected rounds from validated pre-round OOF probabilities, costliest consecutive probability drops between in-round OOF states starting at the in-round `t=0` 5v5 unplanted state, and first-kill rate percentiles over every team-series with scored valid rounds.
- **Definition and safeguards:** First-kill rate is canonical team first kills divided by all scored rounds in a team-series; league percentile is the inclusive weak empirical rank (`rate <= selected rate`) over 1,634 team-series, including the selected team-series itself. Expected values use only `oof_probability`; fold presence, game-level fold consistency, round labels, keys, ranges, and outcome-time bounds are checked.
- **C9–NRG result:** From the final persisted OOF artifacts, Cloud9 series `2843069` gets Corrode 2 actual / 6.28 expected, Haven 13 / 14.01, Lotus 10 / 11.57, and 25 / 31.86 overall. NRG gets 36 / 29.14 overall; expected rounds are complementary. Cloud9 first-kill rate is 24/61 (39.34%), 15.6059th percentile over 1,634 team-series. The corrected in-round-only top three are Corrode R11 (0.570066), Lotus R5 (0.553861), and Corrode R10 (0.521866). Expected-round and percentile values are computed from the persisted OOF artifacts.
- **Self-review:** The breakdown fails closed on missing or inconsistent OOF predictions rather than falling back to in-sample data. Team-series percentile denominator excludes series without any scored valid round; the population is explicitly 1,634, not all 857 metadata rows. OOF prediction files and processed tables remain ignored.
- **Verification:** `cd backend && uv run pytest -q -s` passed: **63 passed in 21.82 seconds**. Synthetic cases validate team perspective, the full team-series percentile denominator, and rejection of inputs without `oof_probability`.

### Phase 3 self-review and publication

- **Spec re-read:** Re-read `AGENTS.md` §5 Phase 3. Five game-grouped folds, saved OOF predictions, accuracy/log-loss/base-rate, calibration, monotonicity, C9–NRG expected-round ranges, percentile bounds/population, and full backend tests are all covered.
- **Target results:** In-round OOF accuracy **0.790979**, log-loss **0.428981** (base-rate **0.693120**), and 10-bin calibration gap **0.004022** pass. Cloud9 Corrode is 2 actual / 6.27 expected; series total is 25 / 31.86. First-kill league population is 1,634 team-series; percentile is 15.61. No Phase 3 numeric targets were missed.
- **Leakage/model review:** Pre-round predictors contain side, round-start economy, and prior score only; winner/game-result fields are labels or metadata, not features. OOF probabilities are grouped by game and are the only expected-round source. In-round rows use source event state at observed transitions, require feed sequence/time consistency, and exclude terminal-time or later evidence. Alive monotonic constraints are encoded in the classifier and verified by synthetic and real-data count-grid tests.
- **Hard-coded values and fallbacks:** No outcomes or expected results are hard-coded, no thresholds were adjusted to meet targets, and model estimates use fold-held-out predictions. The five-player-per-side check is a game-format integrity check. `requires_data` skips only marked tests with `run ingest first`; time provenance is recorded, with zero game-clock fallback rows in real data and four unavailable terminal timestamps reported/excluded.
- **Findings fixed during self-review:** Added terminal sequence/event-index checks after finding timestamps alone could admit post-outcome evidence; changed equal-time handling to exclude only evidence at the terminal boundary; added time-source telemetry after identifying an unreported fallback branch; made the synthetic ingest assertion key on series ID because parallel worker completion order is nondeterministic. The final suite is green after these fixes.
- **Remaining uncertainty:** 1,610 plant times are after round end, two plant source sequences follow the outcome, two player-event sequences contradict timestamps, one event precedes the outcome in sequence but follows it in time, one death has no confirmed intervening revive, seven rounds have no state-changing event, and four terminal timestamps are absent; all are reported and excluded from affected in-round examples. The first-kill percentile population is all team-series with scored valid rounds, not series metadata rows with no usable game. The Phase 2.1 Ascent baseline was 95.25% (361/379); the cleaned-plant refit is 94.66% (337/356) and is retained as the owner-approved, explicitly bounded exception described below.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`); independent review by Claude Opus 5.5 is pending publication and the ready-to-paste prompt.

### Phase 3.1 post-outcome plant and Ascent containment follow-up

- **Owner direction:** Treat plants at or after round outcome as unplanted for site labels, snapshots, containment, and in-round state. Keep the Phase 3 in-round quality gate on transition rows only; include `t=0` states for timelines and training, report their metrics separately without gating. Diagnose Ascent before any geometry adjustment; any global radius choice must use training positions only, preserve the 1,200-unit floor and approved overrides, and be evaluated on held-out positions only after selection.
- **Post-round result:** Of 28,215 raw valid-session plants, 26,603 are strictly before outcome, 1,610 are after outcome, and two are exactly at outcome. Only before-outcome plants contribute site labels, snapshots, containment, and planted in-round state; the other 1,612 remain in the round records but are unplanted. All 26,603 before-outcome valid plants have 10 snapshot rows.
- **Ablation** (accuracy, log-loss, and mean 10-bin calibration gap):

  | Variant | Rows evaluated | Count | Accuracy | Log-loss | Calibration gap |
  |---|---|---:|---:|---:|---:|
  | A — Phase 3 baseline | All | 270,777 | 0.791097 | 0.429005 | 0.003954 |
  | A — Phase 3 baseline | Transitions | 270,777 | 0.791097 | 0.429005 | 0.003954 |
  | B — post-round fix only | All | 280,488 | 0.791114 | 0.430738 | 0.003718 |
  | B — post-round fix only | Transitions | 280,488 | 0.791114 | 0.430738 | 0.003718 |
  | C — `t=0` rows only | All | 309,745 | 0.754627 | 0.462277 | 0.003280 |
  | C — `t=0` rows only | Transitions | 270,777 | 0.790953 | 0.429051 | 0.003644 |
  | D — both changes | All | 321,073 | 0.756460 | 0.463972 | 0.003103 |
  | D — both changes | Transitions | 280,488 | 0.791242 | 0.430881 | 0.003223 |

  Transition-row base-rate log-loss was 0.693120 (A), 0.692151 (B), 0.693050 (C), and 0.692114 (D). All transition-only gates passed; all-row C/D log-loss is reported but is not gated.
### Phase 3.1 costliest-round timeline correction
- **Before:** The Phase 3 timeline mixed the pre-round OOF probability with in-round OOF states. Cloud9's three largest reported swings were Lotus R2 (0.569), Lotus R5 (0.555), and Corrode R11 (0.549); these could include a model-to-model jump at the first state.
- **After:** Each timeline now starts at the in-round OOF `t=0` 5v5 unplanted state and computes all swings only between in-round OOF probabilities. The current top three are:
  | Rank | Before (mixed timeline) | Swing | After (in-round only) | Swing |
  |---:|---|---:|---|---:|
  | 1 | Lotus R2 | 0.569 | Corrode R11 | 0.570 |
  | 2 | Lotus R5 | 0.555 | Lotus R5 | 0.554 |
  | 3 | Corrode R11 | 0.549 | Corrode R10 | 0.522 |
- **Validation:** `test_costliest_swings_start_from_in_round_t0_not_pre_round` makes the pre-round estimate intentionally diverge from `t=0` and verifies that the reported swing follows only the in-round path. The baseline uses the previously reported Phase 3 values; the updated ranking is recomputed from cleaned-plant data and current five-fold OOF predictions.
- **Cleaned-plant refit and diagnosis:** The fitter uses valid-session, finite-position rows with `planted_before_outcome=true`; valid sessions contain 26,603 such plants, 1,610 plants after outcome, and 2 at the outcome timestamp. The local/ignored overlay `docs/debug/ascent-misses.png` shows 19 held-out and 48 training positions outside the Ascent circles. A-site misses are 30–57 game units beyond the circles, consistent with a non-circular site edge; B-site misses are 100–285 units out near entrances. Plant coordinates are planter positions, not exact spike positions, so they cannot establish the bomb's precise location. Cleaned refit centers changed from pre-cleaning A `[5680.2, -7045.6]` and B `[-3616.4, -7263.1]` to final A `[5675.5, -7051.0]` and B `[-3632.6, -7246.6]`.
- **Rejected training-only multiplier experiment:** A global `1.062362` multiplier was tried using training data only, but it made the circles smaller than the original 1.12 method. It raised Ascent training containment to 1,758/1,812 (97.02%) while lowering held-out containment to 336/356 (94.38%). The experiment was rejected and `RADIUS_SCALE` restored to `1.12`; no per-map hand tuning was done. Its training-only report (not the final geometry) was:

  | Map | Training contained / positioned | Rate |
  |---|---:|---:|
  | Abyss | 637/641 | 99.38% |
  | Ascent | 1,758/1,812 | 97.02% |
  | Bind | 1,375/1,387 | 99.13% |
  | Breeze | 833/839 | 99.28% |
  | Corrode | 1,001/1,003 | 99.80% |
  | Fracture | 938/938 | 100.00% |
  | Haven | 4,446/4,472 | 99.42% |
  | Icebox | 1,347/1,352 | 99.63% |
  | Lotus | 3,840/3,874 | 99.12% |
  | Pearl | 1,828/1,829 | 99.95% |
  | Split | 2,212/2,274 | 97.27% |
  | Summit | 45/46 | 97.83% (reported, not gated) |
  | Sunset | 1,560/1,566 | 99.62% |

- **Final cleaned-plant 1.12 containment:** The computed test reports all-data / held-out counts below. The Ascent exception is owner-approved and bounded by at least 97% all-data containment and at least 337/356 held-out positions; every other map with at least 100 plants retains the 95% held-out gate. Summit is reported without gating.

  | Map | Plants | All-data contained / positioned | Held-out contained / positioned |
  |---|---:|---:|---:|
  | Abyss | 823 | 821/822 (99.88%) | 116/117 (99.15%) |
  | Ascent | 2,255 | 2,183/2,250 (97.02%) | 337/356 (94.66%; approved exception) |
  | Bind | 1,859 | 1,773/1,824 (97.20%) | 251/255 (98.43%) |
  | Breeze | 1,072 | 1,072/1,072 (100.00%) | 123/123 (100.00%) |
  | Corrode | 1,184 | 1,181/1,183 (99.83%) | 88/88 (100.00%) |
  | Fracture | 1,178 | 1,178/1,178 (100.00%) | 210/210 (100.00%) |
  | Haven | 5,748 | 5,706/5,743 (99.36%) | 953/959 (99.37%) |
  | Icebox | 1,761 | 1,703/1,710 (99.59%) | 304/305 (99.67%) |
  | Lotus | 4,753 | 4,698/4,738 (99.16%) | 764/770 (99.22%) |
  | Pearl | 2,435 | 2,430/2,433 (99.88%) | 501/503 (99.60%) |
  | Split | 2,934 | 2,855/2,932 (97.37%) | 505/517 (97.68%) |
  | Summit | 46 | 46/46 (100.00%) | no held-out plants (not gated) |
  | Sunset | 1,854 | 1,838/1,845 (99.62%) | 249/250 (99.60%) |

- **Fresh ingest and focused verification:** Full ingest regenerated 857 series in 403.45 seconds; processed tables total 158.62 MiB. All-session plant counts were 29,575 raw, 27,902 before outcome, 1,661 after outcome, 2 at outcome, and 10 without timing; valid-session counts were 28,215 raw, 26,603 before outcome, 1,610 after outcome, and 2 at outcome. All-session before-outcome source counts are `planter_event=27,373`, `snapshot_planter=0`, `defuser_start=292`, `defuser_event=0`, `spike_event=0`, `alive_attacker_centroid=111`, and `unresolved=126`; the per-map centroid-rejected total is 14. All 26,603 valid before-outcome plants have 10 snapshot rows. The regeneration test passed, and the containment test passed with the explicit exception.
- **Phase 3.1 self-review:** Re-read `AGENTS.md` §5 and checked every Phase 3 target. Five-fold `GroupKFold` keeps each game in one fold; breakdown expected rounds use only attacker-perspective pre-round OOF probabilities (`p` and `1-p`); in-round features use only timestamped state available at or before each prediction time and exclude outcome-time evidence. The in-round estimator carries monotonic alive-count constraints and `test_monotonic` checks a grid on a model trained from real examples. The Ascent exception is explicit and bounded; the 1.062362 experiment was rejected, the original 1.12 multiplier restored, and no per-map tuning was performed. No fake outcomes or hard-coded model results were found. Position fallbacks that do not occur remain reported as zero; the 126 unresolved positions and 14 rejected centroids are not concealed. Uncertainty remains that plant coordinates are planter-position proxies, so the accepted Ascent circular-region misses cannot prove exact spike placement; four terminal timestamps remain unavailable and are excluded.
- **Final verification:** Fresh full ingest processed 857 series in 403.45 seconds and produced 158.62 MiB of Parquet; post-outcome treatment, all source counts, snapshot integrity, containment, and the Ascent exception passed. Model results: pre-round accuracy 0.625705, log-loss 0.626479 vs 0.693147 base rate, calibration gap 0.010296; in-round transition-only accuracy 0.791164, log-loss 0.430952 vs 0.692114 base rate, calibration gap 0.003065. All-row in-round values (accuracy 0.756392, log-loss 0.464034, calibration gap 0.002955) are reported but ungated by the owner-approved transition-only rule; the legacy all-row log-loss threshold is exceeded by 0.004034, while every gated target passes. `cd backend && uv run pytest -q -s` passed **71 tests in 64.68 seconds**. Builder: Junie (`gpt-6-luna`); independent Claude Opus 5.5 review is pending.
- **Tag policy:** Publish the follow-up as `phase-3.1`; do not move the original `phase-3` tag.

### Phase 3.1 independent review and accepted fixes

- **Review:** Claude Opus 5.5 reviewed commit `d2654a7ca9e04131224dc07635965f51e407a15e` against `AGENTS.md` §5. The review found no leakage, fabricated outcomes, prohibited data, or blocking target failures. It reported 71 tests passing, confirmed the owner-approved transition-row in-round quality gate, and noted that the ungated all-row log-loss (0.464034) is above the original 0.46 threshold; this deviation remains disclosed.
- **Accepted findings:** Rounds with no in-round OOF observations were emitted as costliest entries with a synthetic zero swing; missing or null `planted_before_outcome` silently fell back to raw `planted`.
- **Fixes:** Costliest-round ranking now omits rounds with no in-round OOF states without changing actual/expected round totals. In-round example construction raises explicitly when the required plant flag is absent or null. Regression tests cover the no-observation round and both missing-column/null-value cases.
- **Verification:** `cd backend && uv run pytest -q tests/test_breakdown.py tests/test_in_round.py` passed (25 tests). The full-suite and repository safeguards are part of the Phase 4 final validation.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`); independently reviewed by Claude Opus 5.5.

## Phase 4 — Plan Stress-Test engine

- **Asked and decisions:** Implement an offline plan matcher for map, team, opponent, side, named site, optional plant-time window and optional selected-series cutoff. The owner selected one `counterplay.stats.stress_test` service with pure internal helpers and confirmed route/utility markers are display-only because GRID lacks continuous paths and utility landing spots.
- **Built by:** Junie (`gpt-6-luna`). The independent Claude Opus 5.5 review is pending after publication.
- **Matching and chronology:** Team/opponent inputs must resolve to distinct IDs or names among valid-game participants; unknown or aliased-same-team inputs raise instead of silently appearing as sparse data. Valid-session rounds require exact normalized map and named site, `planted_before_outcome=true`, the opponent in the role opposite the planned side, and inclusive plant-time bounds when supplied. Without a window, missing plant time is not an exclusion. The plan-side outcome is attacker victory for attack plans and defender victory for defense plans. Selected-series cutoffs exclude the selected series; candidates must have parseable series dates no later than the selected date and timezone-aware game starts strictly earlier than the earliest valid-game start in the selected series. Unknown or conflicting candidate chronology is excluded; ambiguous selected-series chronology raises. The same cutoff applies to opponent and league samples.
- **Results and spatial payload:** The service reports wins, denominator, win rate and a two-sided 95% Wilson interval, plus a same-map/side/site/window/cutoff league baseline over all teams. For fewer than eight opponent rounds it preserves the measured opponent statistics and adds a clearly labelled league fallback. Only observed plant-snapshot defender positions and kill-event killer/victim coordinates are transformed through the offline map service; missing coordinates are omitted, source IDs/times are preserved, and no positions are invented or interpolated. Markers are echoed as display context and do not filter samples.
- **Computed Lotus/NRG target:** Lotus B attacks against NRG defending yielded **6 wins / 15 rounds (40.00%)**, with a 95% Wilson interval of **19.82%–64.25%**. The same-criteria league baseline is **564 / 928 (60.78%)**. The sample target passes (wins 5–9 and `n` 13–19); no matching criteria were broadened or tuned.
- **Tests:** Synthetic tests cover request validation, known-team identities, map/side/site/window boundaries, outcome perspective, missing-time no-window behavior, display-only markers, same-series/equal/later/ambiguous chronology, Wilson math, the `n=7`/`n=8` fallback boundary, null spatial data, and map transformation. Data-backed `test_lotus_nrg` and `test_no_leakage` use `requires_data`; the focused Phase 4 file passed **19 tests** including both data-backed checks.
- **Full verification:** `cd backend && uv run pytest -q -s` passed **93 tests in 57.99 seconds**. `sh scripts/check-no-data.sh`, the tracked `.zst/.jsonl/.parquet/.duckdb` scan, `git diff --check`, and `git diff --cached --check` all passed; no prohibited data files are tracked.
- **Phase 4 self-review:** Re-read `AGENTS.md` §5. No results are hard-coded; the sample-size threshold and Wilson z-score implement the stated statistical contract. Opponent and league samples share the same matcher and cutoff; selected-series ambiguity raises, candidate ambiguity fails closed, and unknown team identities raise instead of silently appearing as sparse data. Synthetic tests cover role/outcome perspective, exact site/time boundaries, invalid sessions, chronology and missing spatial values; data-backed tests validate the prototype target and cutoff. No network calls were introduced and no GRID files, processed Parquet, raw coordinate datasets, or interpolated tracks were committed. Coordinates in responses are transformed only from existing event observations. Remaining limitations are the documented event-sampled position sparsity and inferred planter-position site labels; API/frontend integration remains out of Phase 4 scope. The pre-existing Phase 3 all-row in-round log-loss remains 0.464034 (above 0.46) but is disclosed and ungated under the owner-approved transition-row rule; transition-only metrics pass.

## Phase 4.1 — independent review fixes

- **Review:** Claude Opus 5.5 reviewed `git diff phase-3.1..phase-4` at `03b9289` and found no blockers, leakage, fabricated results, or prohibited data. Its 93-test run passed; it identified non-blocking spatial-payload and documentation/test-strength findings accepted for this follow-up. The `phase-3.1` review fixes in `e4bf2b2` were also verified: rounds without in-round OOF observations are omitted from costliest rankings, and missing/null `planted_before_outcome` raises explicitly.
- **Accepted fixes:** Plant-snapshot defender output now requires `alive == true`. Kill-location points preserve killer/victim team IDs and attacker/defender side labels, classify `pre_plant` versus `post_plant` from event and plant times, and omit positions when event or outcome timing is unavailable or the event is after `round_end_s`.
- **Matching caveats:** Result metadata and `docs/data-format.md` now state that both opponent and league rates condition on a before-outcome plant, excluding failed pre-plant executes; `request.team` must differ from `opponent` but does not restrict opponent history to that team; and the selected-series cutoff is enforced per game against the selected series' earliest valid `started_at`.
- **Leakage regression:** `test_no_leakage` now checks every kept game start directly against the selected cutoff, verifies the selected series is absent, and demonstrates the real NRG Lotus B opponent sample shrinks from 15 rounds to 10, with later rows removed.
- **Verification:** `cd backend && uv run pytest -q -s` passed **93 tests in 53.78 seconds**; the focused stress-test file passed **19 tests**. `sh scripts/check-no-data.sh`, the tracked `.zst/.jsonl/.parquet/.duckdb` scan, and `git diff --check` passed. Lotus B vs NRG returns 51 defender positions, all alive, and 228 kill locations (100 pre-plant, 128 post-plant); selected-series cutoff returns 31 alive defender positions and 148 kill locations (72 pre-plant, 76 post-plant). All returned kill sides are known in this sample, and no returned kill is after its round outcome.
- **Self-review:** Re-read the Phase 4 matching and spatial contract. Opponent and league rates use the same plant-conditioned matcher and per-game cutoff; the strengthened data test checks the actual retained timestamps and real later-row removal. Unknown kill event/outcome timing fails closed, unknown coordinates remain omitted, kill phase is null when plant timing is unavailable, and no position or result is synthesized. The new synthetic test proves dead defenders and post-outcome kill positions are omitted and both team sides/plant phases are preserved; no new network access or data files were introduced.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`); independent review findings accepted from Claude Opus 5.5. The fresh Phase 4.1 checkpoint is prepared for publication without moving `phase-4`.

## Phase 4.1 — fresh Junie review

- **Review:** Junie reviewed Phase 4.1 commit `927d6e0` and found no blockers. The review confirmed the alive-only defender filter, kill team/side/phase provenance, exclusion of strictly post-outcome kill positions, and the per-game historical cutoff contract; no prohibited data or fabricated results were identified.
- **Timestamp boundary:** `event_time_s <= outcome_time_s` is intentional. A round-winning elimination kill may share the round outcome timestamp, so equal-time kill evidence remains valid; only events strictly after the outcome are excluded.
- **Verification and follow-up:** The reviewed Phase 4.1 suite reported 93 passing tests. This review-log update is a separate documentation checkpoint from the Phase 5 scorecard implementation.
- **Builder/reviewer:** Phase 4.1 was built by Junie (`gpt-6-luna`) and received this fresh Junie review; the independent Claude Opus 5.5 review findings had already been recorded above.

## Phase 5 — adherence scorecard engine

- **Asked:** Implement the owner-approved seven-rule, evidence-backed adherence scorecard from the Phase 5 plan, keep it offline, cover synthetic statuses and timestamp boundaries, validate Cloud9 and Sentinels, and publish only after full-suite and repository safeguards.
- **Built:** Added `counterplay.stats.adherence` with validated plan parameters, a stable seven-rule catalog, valid-session/team/scope selection, pure per-round evaluators, observed-evidence reasons, and aggregate adherence and conditional win metrics. It consumes only `games`, `rounds`, `kills`, `player_events`, and `plant_snapshots`; every rule/round output includes the stable game/session/round key and selected-team win outcome.
- **Cloud9 Lotus target:** Across 289 Cloud9 Lotus rounds, the target-site rule computed **4 met / 150 missed / 135 not applicable**, with `applicable_n=154` and adherence **2.60%**. The 135 N/A records are 134 defense rounds plus one inferred site explicitly outside every named region; 40 attacking rounds had no pre-outcome plant, and 110 known site/time observations missed the requested B/40–65s window. The applicable denominator is therefore one below the prototype's 155-round denominator, as required by the rule's fail-closed outside-region semantics; the ≤10% target passes without tuning.
- **Team/series checks:** Cloud9 series `2843069` produced a team-attributed scorecard for all **61** valid scored rounds. The dynamic Sentinels check resolved valid series `2748748` and scored **61** rounds for team ID `1079`; the test does not hard-code that series selection.
- **Cloud9 series rule counts (`2843069`):**

  | Rule | Met | Missed | N/A | Applicable n | Adherence |
  |---|---:|---:|---:|---:|---:|
  | Target site/time | 1 | 34 | 26 | 35 | 2.86% |
  | Plant before outcome | 22 | 13 | 26 | 35 | 62.86% |
  | Opening duel control | 24 | 37 | 0 | 61 | 39.34% |
  | Early survival | 57 | 4 | 0 | 61 | 93.44% |
  | Trade discipline | 3 | 57 | 1 | 60 | 5.00% |
  | Post-plant conversion | 11 | 11 | 39 | 22 | 50.00% |
  | Plant-time man advantage | 5 | 1 | 55 | 6 | 83.33% |

- **Tests:** Synthetic tests exercise all seven rules' `met`, `missed`, and `not_applicable` paths, inclusive plant/death/trade boundaries, incomplete evidence, valid-session/team selection, empty scopes, denominator arithmetic, and null rates. The three processed-data checks are marked `requires_data`; the existing missing-data skip test verifies the `run ingest first` reason. `cd backend && uv run pytest -q -s` passed **158 tests in 60.34 seconds**.
- **Self-review against `AGENTS.md` §5:** Seven rules (within the 6–8 requirement) use only existing table fields and explicit plan thresholds. The only live-data performance threshold is the specified computed ≤10% rate; other real-data assertions verify non-empty scopes and correct team attribution. No match result is embedded in the implementation. `not_applicable` is excluded from all applicable denominators; zero denominators return null rates. Valid sessions and team perspective are resolved from each game's team IDs; unknown rule evidence is not promoted to success. Site labels remain inferred planter-position proxies, and incomplete trades/snapshots/timestamps fail closed. No network calls, new ingest fields, processed data, or GRID files were added. The Phase 5 functional target passed; no target miss remains.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`), consistent with the Phase 0–6 model requirement. Phase 5 is awaiting the fresh independent review after publication; no reviewer findings have been received yet.

### Phase 5 — fresh Junie review and fail-closed cleanup

- **Review:** Junie reviewed Phase 5 checkpoint `13158e17913722d320f6b0d97b85917116370018`. The 158-test suite passed and the scorecard targets, team attribution, and evidence handling were confirmed. One low-priority gap was identified: target-site scoring treated `plant_site_in_region=null` as a valid site observation, despite the documented requirement to fail closed when region evidence is missing.
- **Accepted fix:** The target-site rule now returns `not_applicable` unless `plant_site_in_region is True`, including both false and null values; the `nearest_outside_region` source remains non-applicable. A regression was first run against the old logic and failed (`met` instead of `not_applicable`), then passed after the fix. The rule contract now explicitly includes missing/null region-membership evidence.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`); fresh review by Junie. The Phase 5 tag remains unchanged; this cleanup is a separate commit before Phase 6.

## Phase 6 — FastAPI backend

- **Asked and decisions:** Implement the typed offline FastAPI contract over Phase 3–5 services, use one lifespan-loaded store with `create_app(store=None)` injection for synthetic tests, keep health available without processed data, and serve map assets only from the committed cache. CORS is configured from `COUNTERPLAY_CORS_ORIGINS` with the Vite origin as default and credentials disabled for wildcard origins.
- **Built:** Added Pydantic v2 request/response models, the `ApiDataStore` loader for seven processed tables and both OOF artifacts, stable error responses, `/health`, `/teams`, `/series`, series breakdown, stress-test, adherence, map metadata and cached PNG routes. `counterplay.maps.cached_map_metadata` exposes the same cached axis-swapped transform, site regions and dimensions used by ingest; image routes resolve paths through `minimap_path`. Added `docs/api.md` with contract examples and OpenAPI/local-run instructions.
- **Phase 5 cleanup:** The null-region fail-closed regression and fresh review note were committed separately as `bfd2a67` (`phase-5: review fixes`); the existing `phase-5` tag remains at `13158e1`.
- **API tests and performance:** Synthetic `TestClient` tests cover every application endpoint, schema validation, readiness, CORS, error bodies, offline image delivery, path traversal, and selected-series/display-only marker behavior. Data-backed API checks cover Cloud9 series `2843069` and a dynamically selected Sentinels series across listing, breakdown, stress-test and adherence. Warm Cloud9 timings were **1.0214 s** for breakdown and **0.7376 s** for stress-test, below the 1.5-second targets.
- **Full verification:** `cd backend && uv run pytest -q -s` passed **175 tests in 62.44 seconds**. The test run emitted one upstream `StarletteDeprecationWarning` about the installed `httpx` integration; no tests failed. The Cloud9 Lotus B/40–65s rule remained computed at **4/154 applicable rounds (2.60%)**, meeting its ≤10% target. The API real-data checks found no Phase 6 target misses.
- **Self-review against `AGENTS.md` §5:** Verified each required endpoint and Pydantic contract, response error mapping (400/404/422/503), app import/startup without processed files, one-time lifespan loading, injected-store disk bypass, CORS default/wildcard behavior, and use of cached map metadata/image paths only. Breakdown passes the two OOF frames; stress-test receives series chronology and preserves strict cutoff plus display-only markers; adherence receives its five required tables. Real API tests verify the C9 breakdown and both warm timings, while dynamic Sentinels responses are schema-validated on all four team-dependent routes. No analytics semantics were duplicated, no network fetches or fabricated positions were added, and no GRID/processed data or prediction caches were added to Git. Remaining limitation: the current `TestClient` dependency emits a deprecation warning; the tests and requests pass, and no dependency change was needed for this phase.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`), the same model used through Phase 0–6. Independent Claude Opus 5.5 Phase 6 review is pending publication.

### Phase 6 — fresh Junie review and accepted fixes

- **Review:** Junie reviewed Phase 6 commit `71fa9086` and found no blockers. The review confirmed the endpoint contracts and reported two low-severity diagnostics/test-coverage gaps: `ApiDataStore.load_errors` was not exposed by `/health`, and the API traversal case returned `unknown_map` before exercising `minimap_path()` containment.
- **Accepted fixes:** `/health` now includes the `load_errors` mapping in its typed readiness response, and `docs/api.md` documents the field and its per-input loader diagnostics. A direct `minimap_path()` regression test injects a known-map cache entry with a path escaping a temporary `data/maps/` root and asserts the containment guard rejects it.
- **Verification:** `cd backend && uv run pytest -q tests/test_api.py tests/test_maps.py` passed **27 tests in 6.69 seconds**. The run emitted the existing upstream `StarletteDeprecationWarning` for the installed `httpx` integration; no tests failed.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`); fresh Junie review. The review fixes are being published separately as `phase-6: review fixes`, without moving `phase-6`.

## Phase 8 — verified AI notes

- **Asked:** Add optional tactical notes to Phase 3–5 analytics from computed JSON only, validate all numeric claims, retry unsupported drafts at most twice before dropping remaining unsupported sentences, keep endpoints functional without credentials, bound provider latency, and document exact configuration.
- **Built:** Added an injectable OpenAI-compatible draft client and a plain function-chain verifier in `counterplay.api.notes`. Notes are added only to breakdown, stress-test, and adherence responses; response serialization omits the optional field when disabled or unavailable. It checks digit-form numbers and common cardinal number words against computed analytics values, with decimal rounding and ratio-to-percent equivalence (`0.6078` supports `60.8%` and `61%`, not `62%`).
- **Provider behavior and configuration:** `COUNTERPLAY_LLM_API_KEY` enables requests; `COUNTERPLAY_LLM_BASE_URL` defaults to `https://api.openai.com/v1`; `COUNTERPLAY_LLM_MODEL` defaults to `gpt-4o-mini`; and `COUNTERPLAY_LLM_TIMEOUT_SECONDS` defaults to 0.8 seconds and is capped at 1.0. Missing keys make no provider calls. Provider errors/timeouts omit notes immediately; unsupported drafts receive no more than two retries, after which sentences with unsupported numeric claims are discarded. `docs/api.md` documents the variables and semantics.
- **Tests:** Fake-client coverage verifies exact and rounded ratio/percentage forms, rejects fabricated percentages, retries and removes unsupported sentences, passes valid notes intact, and omits notes without a key. API tests exercise successful note inclusion and no-key omission on all three analytics routes. A mocked provider timeout verifies the request timeout cap and graceful omission.
- **Full verification:** `cd backend && uv run pytest -q -s` passed **183 tests in 61.80 seconds**. Warm Phase 6 timing checks remain under 1.5 seconds: breakdown **1.0147 seconds**, stress-test **0.7261 seconds**. `sh scripts/check-no-data.sh`, the tracked prohibited-data scan, and `git diff --check` passed; no GRID, processed, or prediction data is tracked. One existing Starlette/httpx deprecation warning remains.
- **Self-review against `AGENTS.md` §5 Phase 8:** The implementation uses only computed response JSON, keeps LLM code injectable, and has no provider dependency on the no-key path. Numeric ratio/percentage conversion is limited to ratio-like statistic fields and uses displayed precision for rounding; fabricated values are rejected and final drafts are sentence-filtered. Timeout is bounded per live request, exceptions degrade to omitted notes, and no Phase 3–5 computations or non-analytics response contracts changed. Remaining limitation: no live credential/provider was exercised; the integration boundary is covered with deterministic fake-client and timeout tests. Common number-word detection covers cardinals, while model instructions request digit-form numeric claims.
- **Builder/reviewer:** Built by Junie (`gpt-6-luna`), consistent with the Phase 0–6 builder model. Fresh Junie review is pending after publication.
