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
- **Data limitation and contract:** Repeat victims occur in 497 game-round-victim groups (481 rounds in 205 series). A targeted raw-feed inspection in series `2748745` found `player-selfrevived-player` with an explicit alive state between deaths; kill-only counts therefore cannot represent alive players. The Phase 3 ingest now retains round-start rosters, timestamped death/revival transitions, and terminal-event time. A valid-session scan found 405,950 active roster rows (five per side in every valid scored round) and 284,853 ordered events (284,092 deaths, 761 confirmed revivals); all have player IDs/alive values or timestamps/order as required. The verified feature/target/fold/baseline contract is in `docs/data-format.md`; no feature or label is inferred from final game results.
- **Testing infrastructure:** Registered and applied `requires_data` to the processed-table checks and site-region fitter regeneration test. Collection skips marked tests with `run ingest first` when processed tables are missing; independent tests continue to run.
- **Pre-round model:** Added `counterplay.models.pre_round` to build paired team-round examples from side, complete round-start economy, and prior-round score only. It rejects missing economic inputs and derives the target from that round's winner without adding outcome fields to the feature set. Five-fold `GroupKFold` by game produced 81,190 OOF probabilities across 1,983 games; accuracy is 0.6257, log-loss 0.6265, and fold-training base-rate log-loss 0.6931. From those OOF probabilities, Cloud9 series `2843069` expected rounds are 6.27 on Corrode (actual 2) and 31.86 total (actual 25), meeting the specified ranges.
- **In-round model:** Added `counterplay.models.in_round` with strictly as-of-time player-state reconstruction, five-fold `GroupKFold` by game, and `HistGradientBoostingClassifier` monotonic constraints `(1, -1, 0, 0, 0)` for attackers alive, defenders alive, time, planted, and time since plant. The pre-round model supplies the initial estimate; in-round examples occur at observed kill/revival/plant state changes. OOF evaluation covers 270,777 observations over 1,983 games: accuracy **0.7912**, log-loss **0.4290**, base-rate log-loss **0.6931**, and mean 10-bin calibration gap **0.0040**; all targets pass. The model's monotonic direction is enforced in the estimator and tested over synthetic count grids.
- **In-round exclusions and review:** The strict builder includes 38,968 of 40,595 valid rounds and reports 1,612 source plant-time/terminal-time inversions, 4 missing terminal times, 3 player-event sequence/time inversions, 1 death without confirmed revival, and 7 rounds without an observed in-round transition. A raw event trace confirmed at least one source-order inversion (the plant follows `team-won-round`); these rounds are excluded, not repaired. A fixed five-second grid was rejected before final validation because it created redundant unchanged states and its interval was not grounded in the event stream; the pre-round model supplies the round-start estimate.
- **Fresh ingest:** 857 series processed in 358.26 seconds; nine tables total 157.18 MiB. `round_start_players` contains 426,926 rows and `player_events` 298,450 rows across all sessions. Plant-position source counts remain planter event 29,031, snapshot planter 0, defuser start 294, defuser event 0, spike event 0, alive-attacker centroid 113, unresolved 137.
- **Verification and status:** `cd backend && uv run pytest -q -s` passed: **55 passed in 12.68 seconds**, no warnings. Pre-round and in-round OOF artifacts are stored only under ignored `data/processed/models/`. Data audit and both model checkpoints are complete; Series Breakdown is next.

### Series Breakdown checkpoint

- **Built:** `counterplay.stats.breakdown` calculates per-map actual/expected rounds from validated pre-round OOF probabilities, costliest consecutive probability drops from the pre-round estimate plus held-out in-round states, and first-kill rate percentiles over every team-series with scored valid rounds.
- **Definition and safeguards:** First-kill rate is canonical team first kills divided by all scored rounds in a team-series; league percentile is the weak empirical rank (`rate <= selected rate`) over 1,634 team-series. Expected values use only `oof_probability`; fold presence, game-level fold consistency, round labels, keys, ranges, and outcome-time bounds are checked.
- **C9–NRG result:** Cloud9 series `2843069` gets Corrode 2 actual / 6.27 expected, Haven 13 / 13.99, Lotus 10 / 11.60, and 25 / 31.86 overall. First-kill rate is 24/61 (39.34%), 15.61st percentile. The largest single probability drop is 0.5890 in Lotus round 2. Targets pass; all values are computed from current tables and OOF files.
- **Self-review:** The breakdown fails closed on missing or inconsistent OOF predictions rather than falling back to in-sample data. Team-series percentile denominator excludes series without any scored valid round; the population is explicitly 1,634, not all 857 metadata rows. OOF prediction files and processed tables remain ignored.
- **Verification:** `cd backend && uv run pytest -q -s` passed: **59 passed in 19.64 seconds**. Synthetic cases validate team perspective, the full team-series percentile denominator, and rejection of inputs without `oof_probability`.