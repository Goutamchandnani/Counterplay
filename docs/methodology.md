# Counterplay methodology

Counterplay turns historical VALORANT match records into three coach-facing workflows: review a series, evaluate a proposed plan against comparable history, and measure adherence to tactical rules. The backend reuses the same processed tables and committed offline map geometry; it does not synthesize player paths, spike coordinates, or ability landing points.

## Data boundaries and map geometry

GRID's match feed is licensed for the hackathon and is not included in this repository. Ingestion streams the compressed feed and writes local Parquet tables. Processed tables and model OOF predictions are ignored by Git and must be supplied privately at runtime. See [data-format.md](data-format.md) for observed event fields, completeness, and edge cases.

The committed `data/maps/` cache contains public Valorant API metadata, minimap images, and reviewable site-region JSON. `counterplay.maps.game_to_minimap` applies the API's affine transform with the owner-confirmed axis swap:

```text
minimap_x = (game_y * xMultiplier + xScalarToAdd) * image_width
minimap_y = (game_x * yMultiplier + yScalarToAdd) * image_height
```

Site regions are circles anchored to named callouts. For fitted maps, centers are formed from valid-session, before-outcome plant-position clusters and radii use `max(1200, 1.12 × training-set p95 radial distance)`; the held-out split is deterministic from the first eight SHA-256 hex digits of `series_id` modulo five. Bind and Icebox use the documented callout anchors and approved radius overrides; Icebox B was not widened. Plant coordinates are planter-position proxies, not authoritative spike locations. Out-of-circle labels retain explicit source and membership metadata rather than being represented as contained.

The Phase 3.1 cleaned-plant held-out containment gate is at least 95% for maps with at least 100 plants, with the owner-approved Ascent exception: 337/356 held-out (94.66%) and at least 97% all-data containment. Ascent misses appear at non-circular site edges/entrances, and the 1.062362 training-only radius experiment was rejected; no per-map hand tuning was done. Smaller maps are reported without gating.

## Series Breakdown and win-chance models

The pre-round classifier uses round-start side, both teams' observed economy, and score before the round. The in-round classifier uses elapsed time, alive players per side, planted state, and time since plant. Both use five-fold `GroupKFold` by game, and the breakdown consumes only out-of-fold predictions. Pre-round expected rounds use one attacker-perspective probability and its complement for the two teams. In-round models enforce monotonic constraints so increasing attackers alive cannot reduce attacker win chance while other features remain fixed.

In-round quality is gated on observed transition rows, the same cohort as the Phase 3 evaluation; initial `t=0` 5v5/unplanted rows support timelines and costliest swings and are reported separately but are not part of that gate. The final Phase 3.1 transition-row OOF metrics were accuracy 0.791164, log-loss 0.430952 versus 0.692114 base-rate log-loss, and 0.003065 mean 10-bin calibration gap. All-row metrics are disclosed in `docs/data-format.md`; the all-row log-loss exceeds the original 0.46 target and is ungated under the owner-approved transition-only rule.

Costliest swings compare consecutive in-round OOF states only; the pre-round model does not seed a swing. First-kill percentiles are inclusive weak empirical ranks over every eligible team-series, including the selected series itself.

## Plan Stress-Test

Historical matches are selected by exact map, planned side, named inferred site, a before-outcome plant, and an optional inclusive plant-time window. The planned side's win is counted (attacker win for attack plans; defender win for defense plans). Both opponent and league rates are conditional on a successful before-outcome plant, so rounds with failed pre-plant executes are excluded from both.

For a selected-series cutoff, the selected series is excluded. Its earliest valid game start defines the cutoff; each candidate game's `started_at` must be strictly earlier, and candidate series dates must be valid and no later than the selected series date. The same rule is applied to opponent and league samples. This is a per-game historical cutoff, not a series-wide ordering approximation.

The service reports observed wins and `n`, win rate, the two-sided 95% Wilson score interval, and the same-criteria league baseline. At `n < 8`, it marks low sample and presents the league pattern as a fallback without replacing the observed result. Defender points are alive players from plant-time snapshots; kill positions come from observed kill events and omit strictly post-outcome events. Optional route/utility markers are display-only because the feed has neither continuous paths nor utility landing spots.

## Adherence Scorecard

The scorecard evaluates seven rules using existing processed evidence: target site and plant-time window; plant before round outcome; opening-duel control; early survival; trade discipline; post-plant conversion; and plant-time man advantage. Thresholds such as the timing window, death limit, and trade interval are plan inputs. Each round/rule is `met`, `missed`, or `not_applicable`; incomplete evidence and inapplicable triggers do not count as success or failure.

For each rule, `applicable_n = met_count + missed_count`; adherence is `met_count / applicable_n` and is null when that denominator is zero. Win rates when met and missed report their own numerator/denominator and are null for zero denominators. Round records retain the reason and observed evidence so coaches can inspect aggregate results.

## Verified AI notes

Notes are optional summaries of the exact computed Phase 3–5 response data. The provider is injectable; absent credentials and provider errors omit notes without failing analytics requests. Each draft is checked against numeric evidence from the computed JSON, excluding identifier and string fields. Unsupported numeric claims trigger up to two retries after the initial draft; any remaining sentence with an unsupported number is removed. Live provider requests default to a 4-second timeout, capped at 4 seconds; the no-key path does not call the provider.

Displayed numbers use an inclusive half-unit-at-last-shown-digit tolerance (`0.5 × 10^(e − d) + 1e-12` for a mantissa with `d` displayed decimal places and exponent `e`). Ratio/percentage equivalence is allowed only for ratio-like computed fields and their corresponding percentage display, with the same display-precision tolerance. Scientific notation is tokenized as a complete number. Raw IDs, timestamps, and identifier-like values are not numeric evidence and are prohibited in the notes prompt. Provider calls use a 4-second default and maximum timeout; the `<1.5s` warm API target applies to the deterministic/no-key path, while live provider latency is external.