---
sessionId: session-261211-134815-4fgg
---

# Requirements

### Overview & Goals
Record the fresh Phase 4.1 Junie review outcome and the timestamp-boundary note, then implement **Phase 5: Adherence Scorecard engine**. The engine turns a tactical plan into seven evidence-backed rules, scores eligible rounds as `met`, `missed`, or `not_applicable`, and reports per-rule adherence, conditional win rates, and round-level details.

The owner approved this plan before implementation. Record measured results, assumptions, self-review, and builder/reviewer information in `docs/build-log.md`.

### Scope
**In scope**
- Record the fresh Phase 4.1 review result and note that `event_time_s <= outcome_time_s` is intentional because the round-winning elimination kill may share the outcome timestamp.
- Add one cohesive offline module, `counterplay.stats.adherence`, using only the currently ingested `games`, `rounds`, `kills`, `player_events`, and `plant_snapshots` tables.
- Instantiate seven rules for a selected series or team/map slice, score each eligible round, and return per-rule metrics plus round-level status.
- Add synthetic unit coverage for every rule's statuses, timestamp boundaries, applicability, and empty-denominator behavior; add `requires_data` checks for Cloud9's Lotus attack slice, Cloud9 series `2843069`, and a valid Sentinels series.
- Document exact rule definitions and missing-data behavior, run the full suite and repository safeguards, self-review against `AGENTS.md` §5 Phase 5, and publish `phase-5` without moving earlier tags.

**Out of scope**
- FastAPI endpoint integration (Phase 6), frontend, AI notes, model retraining, new ingest fields, network access, and changes to Phase 4 stress-test matching or coordinate logic.
- Inventing missing site/time/player evidence or committing GRID/processed data.

### Functional Requirements
The plan expands into these seven rule objects, each evaluated only from observed fields:
1. **Target-site plant window:** attacking rounds are eligible. No before-outcome plant is `missed`; a known site/time is `met` only when both match the plan. A plant with missing site/time or an outside-region inferred label is `not_applicable`, not guessed.
2. **Plant before outcome:** attacking rounds are eligible; true is `met`, false is `missed`, and null is `not_applicable`.
3. **Opening duel control:** a round is eligible only when its canonical `first_kill` event is present; `met` when the selected team gets it, otherwise `missed`. Missing canonical first-kill evidence is `not_applicable`.
4. **Early survival:** configurable default: no more than one selected-team death at or before 20 seconds. Use timestamped `player_events` death transitions through `min(20s, round_end_s)`, including events exactly at the boundary; require a finite round end and usable death timestamps, otherwise mark `not_applicable`.
5. **Trade discipline:** for rounds with one or more selected-team kill deaths, every such death must be traded by a teammate killing the original killer within an inclusive 3-second window, with both events at or before `round_end_s`, to be `met`; any untraded eligible death is `missed`. No qualifying deaths or incomplete required kill identity/timing/outcome is `not_applicable`.
6. **Post-plant conversion:** attacking rounds with `planted_before_outcome=true` are eligible; an attacker win is `met`, an attacker loss is `missed`, and rounds without a qualifying plant are `not_applicable`.
7. **Plant-time man-advantage conversion:** attacking rounds with a qualifying plant and complete 10-player snapshot are eligible only when the attackers have more alive players than defenders at the snapshot; an attacker win is `met`, a loss is `missed`, and no advantage or incomplete snapshot is `not_applicable`.

For each rule, return `met_count`, `missed_count`, `not_applicable_count`, `applicable_n = met_count + missed_count`, `adherence_rate` (null when `applicable_n == 0`), win numerator/denominator and rate when met and missed, plus one status record per scored round. Filter to valid game sessions and the requested team; scope by `series_id` or by team with optional map. Use game team IDs and `rounds.attacking_team` to determine side and outcome; do not infer missing values.

### Non-Functional Requirements
- Scoring and tests remain offline and use only processed Parquet tables; no new ingest schema or network calls.
- Keep evidence provenance visible and classify unknown/incomplete evidence as `not_applicable`; never invent values or treat missing values as successful execution.
- Do not commit GRID files or processed Parquet. Inspect the pre-existing `.idea/counterplay.iml` and plan-file diffs and stage only intentional Phase 5 files.

# Technical Design

### Current Implementation
- `backend/counterplay/ingest/parse.py` defines the Phase 5 source contracts: `games` has session validity, map, teams and names; `rounds` has side, winner, plant outcome/site/region/time and terminal time; `kills` has canonical first kill, actor/team IDs and `t_s`; `player_events` has team/player, `death` transition and event time; `plant_snapshots` has team/side/alive for plant-time rosters.
- `backend/counterplay/stats/breakdown.py` demonstrates the existing Polars-based stats style; `backend/counterplay/stats/stress_test.py` shows cohesive service functions and internal pure helpers, but has no Phase 5 scoring behavior to extend.
- `backend/tests/conftest.py` registers `requires_data`, skips marked tests with `run ingest first` when processed tables are missing, and provides all nine ingested tables through `processed_tables`.
- `backend/tests/test_stress_test.py` is the reference for synthetic Polars fixtures and `requires_data` real-data checks; no Phase 5 adherence module exists.

### Key Decisions
- **One cohesive stats module:** add `counterplay.stats.adherence` with pure helpers for valid-round selection, each rule evaluator, aggregation, and response construction; do not create an API endpoint before Phase 6.
- **Seven evidence-backed rules:** use the exact catalog in Requirements, sourcing only fields already emitted by `parse.py`. Defaults are plan-site/time bounds, at most one death by 20 seconds, and trade within 3 seconds; expose these as plan parameters rather than fitting them from the target test.
- **Three-state scoring:** `not_applicable` means the rule's trigger does not apply or required evidence is absent/incomplete. It is excluded from `applicable_n`; missing evidence is never converted to a pass or fail without an explicit rule contract.
- **Generic team perspective:** resolve the selected team from each valid game, derive attack/defense from `rounds.attacking_team`, and count round winners by team ID. Support a chosen `series_id` or a team/map slice for later-series comparison.
- **No new ingest fields:** compute trades from `kills`, early deaths from `player_events`, and plant-time alive advantage from complete `plant_snapshots`; the scorer consumes existing tables without retraining or data mutation.

### Proposed Changes
- Implement `build_adherence_scorecard(...)` in `backend/counterplay/stats/adherence.py`, with pure helpers for selecting valid rounds, evaluating the seven rules, and aggregating per-rule and per-round results.
- Join the current ingested tables in memory by `(game_id, session, round_number)` and use deterministic IDs/order. Reject ambiguous team or series selections rather than returning a misleading empty scorecard.
- Mark real-data tests with `requires_data`; test the Cloud9 Lotus attack plant-B/40–65s slice, Cloud9's series `2843069`, and a valid Sentinels series chosen from processed tables.
- Update `docs/data-format.md` with rule thresholds, inclusivity, round eligibility, missing-evidence semantics, and denominator definitions. Update `docs/build-log.md` with the Phase 4.1 review note and Phase 5 measured results/self-review.

### Data Models / Contracts
Each generated rule has a stable `rule_id`, label, rule parameters, and evidence/source description. The scorecard returns selected team/scope metadata, `rounds_scored`, and `rules[]`; each rule includes `met_count`, `missed_count`, `not_applicable_count`, `applicable_n`, `adherence_rate`, `win_rate_when_met` and `win_rate_when_missed` (each with wins and denominator), plus `round_results[]` keyed by game/session/round with status and a concise observed reason. Rates are null when their denominator is zero. No model predictions, league comparison, or inferred player positions are part of this Phase 5 contract.

### Architecture Diagram
The scorecard module consumes the existing processed tables and emits computed rule statuses and summaries; all rule-specific calculations stay testable as pure helpers.
```mermaid
graph LR
PLAN[Plan and scope] --> SCORE[stats.adherence]
TABLES[Processed tables] --> SCORE
SCORE --> DETAIL[Per-round statuses]
SCORE --> SUMMARY[Rule metrics and win rates]
```

### File Structure
```
backend/counterplay/stats/adherence.py       (new; pure rule evaluation and aggregation)
backend/tests/test_adherence.py               (new; synthetic rules and requires_data checks)
docs/data-format.md                           (modify; definitions, applicability, response contract)
docs/build-log.md                             (modify; Phase 4.1 review note and Phase 5 results/self-review)
.junie/plans/phase0-finish-and-phase1-ingest.md (modify; this pending plan)
```

### Risks
- **Inferred site labels:** `plant_site` is derived from planter-position proxies; require an in-region known label for the site rule and report outside-region labels as not applicable.
- **Sparse or incomplete event evidence:** timestamp, team/player ID, or snapshot gaps can affect trade/survival/man-advantage applicability; fail closed to `not_applicable` and report counts rather than inventing observations.
- **Rule definitions can overclaim:** keep 3-second trade semantics, inclusive time boundaries, death window, and advantage condition explicit in docs and tests; do not tune thresholds against Cloud9's test result.
- **Team generality:** resolve team IDs from each game and include a Sentinels real-data check so implementation does not assume Cloud9 or a fixed series.

# Testing

### Validation Approach
- Use synthetic Polars frames to test every rule's `met`, `missed`, and `not_applicable` paths, inclusive timestamp boundaries, unknown evidence, and zero applicable denominators.
- Mark all processed-data tests `requires_data`; without Parquet they must skip with the existing `run ingest first` reason.
- Run the full suite from `backend/`, `sh scripts/check-no-data.sh`, tracked prohibited-data scan, and whitespace checks before publication.
- Self-review against `AGENTS.md` §5 Phase 5 for unsupported/invented fields, biased applicability, hard-coded results, silent fallbacks, untested paths, and incorrect team perspective.

### Key Scenarios
- Each of the seven rule evaluators has synthetic `met`, `missed`, and `not_applicable` cases; cover site/time and death/trade boundaries, incomplete evidence, a rule with zero applicable rounds, and null-rate handling.
- Aggregate checks verify `applicable_n == met_count + missed_count`, adherence numerator/denominator, win-rate numerators/denominators for both met and missed, and per-round status coverage.
- `requires_data` Lotus plant rule: score Cloud9's Lotus attack rounds for plant B in the inclusive 40–65 second window; assert a computed rate `<= 0.10`, explicitly report `met_count` and `applicable_n`, and log actual measured values without asserting the prototype's exact 4/155.
- `requires_data` full-series checks score Cloud9 in series `2843069` and a valid Sentinels series dynamically selected from processed games; verify non-empty, correctly attributed team-perspective rounds where source data exists.

### Edge Cases
- No eligible rounds, a rule with zero applicable rounds, only not-applicable rounds, ties or null winners, invalid sessions, duplicate round keys, and ambiguous team/series selection.
- Plant absent, post-outcome or equal-to-outcome timestamps, null or outside-region site labels, exact 20-second death and exact 3-second trade boundaries, missing event times/IDs, incomplete plant snapshots, and no man advantage.
- A live-data miss (including the Lotus `<=10%` target) is reported with computed numerator and denominator; rule logic and thresholds are not changed to force a pass.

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

### * Step 39: Document, self-review, and publish Phase 5
The Phase 5 implementation, verified test results, limitations, and self-review are recorded and published as `phase-5`.
- Update `docs/data-format.md` with rule definitions, inputs, eligibility, three-state semantics, and aggregate denominators; update `docs/build-log.md` with measured Cloud9 counts/rates, issues, and Junie model/review status.
- Run `cd backend && uv run pytest -q -s`, `sh scripts/check-no-data.sh`, the tracked prohibited-data scan, and whitespace checks; self-review against `AGENTS.md` §5 for invented evidence, silent fallbacks, test tuning, and unmet targets.
- Explicitly stage only intended files; commit `phase-5: adherence scorecard`, push `main`, tag/push `phase-5`, and confirm the remote tag without moving `phase-4` or `phase-4.1`. Stop on any push failure, then provide the fresh reviewer prompt and stop before Phase 6.