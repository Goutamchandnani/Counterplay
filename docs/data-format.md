# GRID VALORANT event format notes

## Sources and streaming

The GRID starter repository is checked out beside this project with `val`, `val-ability-supplements`, and `meta` available. Read the feed and supplement as Zstandard-compressed JSON Lines with `zstandard`; do not materialize decompressed copies. The default data location is `../stl-hackathon-2026-grid-starter`, overridden by `STL_DATA_DIR` through `counterplay.config.data_dir()`.

Each feed line is an envelope containing `id`, `correlationId`, `occurredAt`, `seriesId`, `sequenceNumber`, and `events`. `occurredAt` is the event time in UTC; a line can contain multiple events. The inspected `2843069` feed begins with `grid-started-feed`, followed by ordinary event envelopes. Sequence numbers are ordered within a feed session and restart at `grid-started-feed`; use that event (not `series-started-feed`) to track sessions.

The starter README and `AGENTS.md` define `seriesState` as a full snapshot only when `includesFullState` is true. Other `seriesState` values and `seriesStateDelta` are partial; absence of a game or field is not a deletion. Explicit `!` events reverse earlier events. IDs are strings. The last full state in each session contains the final result, while `meta/games.csv` provides game results and the `session` / `session_valid` fields used to associate validity with a session.

## Observed events and state

The inspected series `2843069` contains three maps and 61 rounds in total. The streamed feed includes these VALORANT event types:

| Purpose | Observed event types and fields |
|---|---|
| Round lifecycle | `game-started-round`, `round-started-freezetime`, `round-ended-freezetime`, `team-won-round`, `game-ended-round`. A round actor ID is shaped like `round-1`. |
| Round winner | `team-won-round` has the winning team as `actor`; its state includes `round.won` and `round.winType` (for example, `opponentEliminated`). Team score is in game/team state. |
| Kills / first kill | `player-killed-player` has the killer as `actor` and victim as `target`. Player state includes event-time positions under `game.position`; GRID's round-level `firstKill` flag is retained as `grid_first_kill` for auditing. |
| Objectives | `player-completed-plantBomb` and `team-completed-plantBomb` both indicate a plant; the latter can carry partial game/player state without a player actor. Defuse and explosion events include `player-completed-defuseBomb` and `player-completed-explodeBomb`. |
| Ability casts | `player-used-ability` in GRID, joined to supplement rows by `grid_event_id == events[].id`. |
| Economy | Team and player state can include `money`, `loadoutValue`, and `netWorth`; team state also carries the score. State may be partial, so use full-state boundaries or merge deltas rather than treating missing values as zero. |

Plant-time full states can contain roster entries with `participationStatus: inactive`; these are substitutes/bench players, not active participants in the 10-player snapshot. Keep active participants only and deduplicate by player ID within the planted round, using the latest plant snapshot if the feed repeats a plant event.

For `team-completed-plantBomb`, the parser marks the round planted and records the available player rows from the event state. If its partial state omits sides, alive flags, or participation status, these come from the round-start state; alive status is then reconciled with preceding `player-killed-player` events in that round. Plant-position inference prefers the planter's event position and uses the plant-time snapshot only under the approved fallback rules below. With the planter absent, the alive-attacker centroid is used only when every reconstructed alive attacker has a plant-time position and all are within the approved 2,000-unit cohesion radius; otherwise the position/site remains null. Bomb-outcome rounds (`bombDefused` / `bombExploded`) and rounds with a defuse event are also marked planted, even when the plant event itself is absent.

The canonical `first_kill` column marks exactly one kill per round with kill events: the earliest `occurredAt` timestamp wins, with feed/event order breaking equal-time ties (or choosing the first event when timestamps are absent). The raw GRID value remains separately available as `grid_first_kill`, since the feed can repeat the flag or omit it on rounds with kills. `occurredAt` is the envelope timestamp, so event order is the deterministic tie-breaker within an envelope.

In `2843069`, `game-started-round` has the game UUID as its actor ID and `round-N` as its target ID; its game state includes the teams' sides. The `seriesState.games` array is cumulative in full snapshots: the current game is not necessarily at index zero. Track the current game by UUID (from `series-started-game` / `game-started-round`) and select that ID from the state array. The round winner event targets the same `round-N` ID.

A full scan found 29 valid-session round IDs with no `team-won-round`; none had a plant or defuse, and only two had kill events. The `team-won-round` totals across valid games match the final scores in `meta/games.csv`. Treat these as unscored/canceled round records: omit them from valid-game round and event tables, renumber scored rounds consecutively, and retain the original GRID index as `source_round_number`.

At the inspected plant in `2843069`, the event had `includesFullState: true`. Its `seriesState.games[].teams[].players` contained exactly 10 player records, each with a position and `alive` value. The planter's top-level `actor.state.position` was null, but `actor.state.game.position` contained a coordinate. Neither field is an authoritative bomb coordinate or named site, so site labels are explicitly inferred, not GRID-provided.

## Plant-position and site inference

GRID does not provide an authoritative bomb coordinate or named site in the plant event. `plant_x` / `plant_y` are therefore position proxies, and `plant_site` is inferred. Position resolution order is:

1. Use the planter's `actor.state.game.position` from the plant event when available (`planter_event`, confidence `1.0`).
2. Otherwise, match the planter's player ID to the nearest plant-time snapshot within ±5 seconds (`snapshot_planter`, confidence `0.95`).
3. Use the defuser's position at the defuse start/event when available (`defuser_start`, confidence `0.75`; `defuser_event`, confidence `0.65`).
4. Use an explicit spike/objective coordinate on a detonation or defuse event when present (`spike_event`, confidence `0.9`).
5. As the last position fallback, use the alive-attacker centroid only when every alive attacker has a position and lies within 2,000 game units of the centroid (`alive_attacker_centroid`); its confidence is `1 - max_distance / 2000`.

Then assign the position to the nearest named circle from the committed map cache. If the nearest and second-nearest region-center distances are within 10% (`d2 <= 1.1 * d1`), leave `plant_site` null. An accepted centroid position must be inside a named circle or within 300 game units of one; otherwise `plant_site` is null and `plant_site_source` is `centroid_rejected`. `plant_site_in_region` is true when the position lies inside any named circle, false when a position is outside every circle, and null when no position is available. Non-rejected outside-circle positions use `plant_site_source=nearest_outside_region`; their nearest-site labels remain unchanged, and the geometric confidence remains `0.0` for these out-of-region assignments. In-region assignments use the relative distance margin `(d2 - d1) / d2`; this is a geometric score, not a calibrated probability. `plant_position_confidence` records confidence in the coordinate source separately.

Full-ingest position-source counts across 29,575 planted rounds are `planter_event=29,031`, `snapshot_planter=0`, `defuser_start=294`, `defuser_event=0`, `spike_event=0`, `alive_attacker_centroid=113`, and `unresolved=137`. The snapshot-planter fallback resolved zero real rows because 89 plant events (36 Bind, 53 Icebox) identify the actor as a team rather than a player. Each has a full snapshot within ±5 seconds, but the team ID matches no player ID in that snapshot. Three other Bind/Icebox positionless plants have no plant event. A possible future improvement is to identify the planter as the attacker closest to the plant in the ±5-second snapshot; this is not implemented.

Fourteen alive-attacker centroid estimates were rejected (`Bind=6`, `Icebox=5`, `Lotus=2`, `Sunset=1`). Another 35 Bind and 2 Icebox positioned plants lie outside every circle but retain their nearest-site labels with `plant_site_in_region=false` and `plant_site_source=nearest_outside_region`. These assignments are not counted as geometrically contained.

Report `tie_or_missing_null_rate` (a position exists but no site was assigned) separately from `missing_position_rate`. For maps with at least 100 plants, the under-2% tie-or-missing-null target is an assignment-health check; held-out containment of at least 95% is the real geometry gate. All-data containment is also checked, while the series-held-out split measures generalization. Missing-position rate is reported but is not gated. Smaller maps are reported without failing the phase. Never treat inferred labels as directly observed GRID fields.

## Phase 2 maps and coordinates

`scripts/fetch_maps.py` is the explicit network-fetch workflow. It caches the public Valorant API response and minimap images under `data/maps/`; ingestion, tests, and rendering load only those local files. The cache currently contains the 13 maps present in the GRID games tables plus other API map images. Do not fetch maps implicitly.

The API transform uses an axis swap for the game-to-image mapping confirmed by the owner:

```text
minimap_x = (game_y * xMultiplier + xScalarToAdd) * image_width
minimap_y = (game_x * yMultiplier + yScalarToAdd) * image_height
```

The origin is the top-left of the cached PNG, and coordinates are returned in pixels without clamping. The map service validates all cached callouts against image bounds; Ascent A Site is a regression landmark at approximately `(358, 146)`.

Each `data/maps/site-regions/{map}.json` is the one geometry source for assignment, containment tests, and debug rendering. Regions are inclusive circles in game-space units, each named by the API `superRegionName` and anchored to its API `Site` callout. For the first geometry attempt on maps other than Bind and Icebox, circle centers are the valid-session plant-position cluster centroids assigned to the nearest callout; radii are `max(1200, 1.12 * training-set p95 radial distance)`. The held-out split is deterministic by `SHA-256(series_id)` first eight hex digits modulo five. Bind and Icebox received a second, callout-centered attempt, with radii estimated from the same training-only plant clusters. The files contain no raw plant points.

Final site-region adjustments preserve simple API-callout-centered circles and the previously validated held-out split. Bind B's radius increased from 1,200 to 1,250 game units to include a compact four-plant-event cluster toward Hookah. Icebox A's radius increased from 1,632 to 2,070 to include a 14-point exterior cluster left of A (9 planter-event, 4 defuser, 1 centroid estimates); held-out containment still passes. Icebox B was left unchanged: its six exterior positions were all centroid estimates, and widening the circle would label those speculative mid-lane positions as B.

On Bind, 17/1,917 positioned plants have a tie-or-missing site label (0.89%), 38/1,955 lack positions (1.94%), and 1,865/1,917 are contained (97.29%; held-out 98.48%). On Icebox, 5/1,815 positioned plants have a tie-or-missing site label (0.28%), 54/1,869 lack positions (2.89%), and 1,808/1,815 are contained (99.61%; held-out 99.71%). All qualifying maps pass the tie-or-missing-null target and held-out containment gate; Summit has 48 plants and is reported without gating. The strict null-rate xfail was removed after the tie-or-missing-null target passed. No geometry change was made to compensate for missing positions.

In Corrode round 1, the game clock counted down during freezetime, reset for live play, and can reset again after a plant. For `t_s`, `plant_time_s`, and `round_end_s`, use envelope `occurredAt` relative to the `game-set-gameClock` event after `round-ended-freezetime`; this excludes the buy phase and remains monotonic across the post-plant clock reset. Use the game-clock-derived elapsed time only when the live-round timestamp origin is unavailable. Preserve UTC `occurredAt` separately where useful.

## Ability supplement

`val-ability-supplements/{seriesId}.jsonl.zst` is sorted by `occurred_at`. A row's `grid_event_id` joins to a `player-used-ability` event ID, and `occurred_at` matches its envelope timestamp. Use `in_grid` to distinguish casts represented in GRID. Spatial data is under `interpolated.position` and `interpolated.view`; retain the supplement's `quality` and do not infer ability landing locations. The inspected `2843069` supplement has 2,399 rows.

## Validity and known inspection

`meta/games.csv` has one row per game and includes `session` and `session_valid`; all three `2843069` game rows are session `1` and valid. Keep session validity attached to each game, and exclude invalid sessions from result-integrity assertions without discarding their source rows. The metadata also includes game IDs, map names, team IDs/names, sides, scores, and winner team IDs.

The `2843069` feed scan found 435 kills, 43 plants, 17 defuses, and 5 bomb explosions. These are inspection counts, not expected constants for parser tests. Never commit the GRID repository, source extracts, or derived GRID data to this project.

## Phase 3 modeling data contract

The Phase 3 audit uses only local processed Parquet and the streamed GRID source; neither GRID nor processed artifacts are committed. In the current valid-session cohort there are 1,983 games and 40,595 scored rounds with a winner in every row. Pre-round examples are team-round observations: each scored round yields one row for each of its two teams (81,190 observations), and the target is whether that team wins the round. The attacking/defending feature comes from the round-start team side, not the eventual winner. The previous score is computed from winners of earlier scored rounds in the same game; final game scores and the game winner are not features.

Each valid round has exactly two round-start economy rows keyed by game, session, round, and team. All observed `money`, `loadout_value`, and `net_worth` values are present in those rows. The pre-round feature set uses side, that team's and its opponent's round-start economy, and each team's score entering the round. Five-fold `GroupKFold` uses `game_id`; both team-perspective rows from a round stay in the same fold. The training-fold class rate is the baseline. Breakdown expected rounds must sum only the team's out-of-fold pre-round probabilities, never predictions from a model trained on that game's rounds. Prediction artifacts belong under ignored `data/processed/models/`.

The in-round target is whether the attacking team ultimately wins the round; the `winner` field is label-only. The pre-round model supplies the initial round estimate; in-round observations begin only at observed kill, confirmed revival, or plant state changes, strictly before the `team-won-round` event. Features are elapsed round time, attackers alive, defenders alive, whether the plant has occurred by that time, and elapsed time since plant (zero before plant). State changes are reconstructed only from round-start active rosters and kill/revive events whose event times are at or before the prediction time; the result event and all later events are excluded. The round timer can reset to a post-plant clock, so event time is measured from the live-round clock-origin envelope using GRID's `occurredAt` timestamp; the game-clock-derived elapsed time is used only when that timestamp origin is unavailable. Rows are grouped by game for five-fold OOF evaluation, and the fold-training base rate is the in-round baseline. Alive-count monotonic constraints are required in the classifier, rather than relying only on a test over sampled inputs.

Phase 1's tables did not retain round-start rosters, revival transitions, or terminal-event time. The Phase 3 ingest now emits `round_start_players`, `player_events`, and `round_end_s`; among valid rounds it retains 405,950 active roster rows (exactly five players per team for each of 40,595 rounds, with no missing player IDs or alive values) and 284,853 timestamped/ordered player events (284,092 deaths and 761 confirmed revivals). Round-start inactive substitutes remain separately marked and are excluded from alive counts. The round-start plant snapshot still has exactly 10 players for each planted round but does not supply round-start state for unplanted rounds. A full valid-session scan found 497 `(game, round, victim)` groups with repeated victims; actual revival events are now represented, and one round is rejected because a later death has no confirmed intervening revival. Alive counts are reconstructed from the active roster and explicit event transitions, never as five minus cumulative kills.

Of 40,595 valid scored rounds, the state builder uses 38,968 rounds to produce 270,777 observations. It reports and excludes 1,612 rounds where the recorded plant event time is at or after `team-won-round`, four missing terminal timestamps, three rounds where player-event timestamps contradict GRID sequence order, one death-without-confirmed-revival round, and seven rounds with no observed in-round state change. The timestamp inversions are present in the source feed; for example, one event sequence records `team-won-round` before a subsequent plant event. Those rows are not reordered or repaired. Each usable active roster must contain five players on each side, all transition times and event-order keys must be present, and every prediction time is strictly before the outcome while including only evidence at or before that time.

With event-transition sampling, five-fold game-grouped OOF in-round predictions achieve 0.7912 accuracy, 0.4290 log-loss versus the 0.6931 fold-training base-rate log-loss, and 0.0040 mean absolute gap across nonempty equal-width probability bins. The final OOF artifact is ignored under `data/processed/models/in_round_oof.parquet`. A fixed five-second grid was rejected before final validation because it creates repeated unchanged snapshots and its interval was not grounded in the event stream; the pre-round model supplies the initial estimate, and in-round scoring starts at observed kill/revival/plant transitions.

Pytest tests that require the complete processed dataset carry the registered `requires_data` marker. They are skipped with a `run ingest first` reason when required Parquet tables are absent; parser, map-cache, and synthetic inference tests remain runnable without processed data.

The first pre-round model run generated 81,190 game-held-out probabilities from five-fold `GroupKFold` (1,983 games). Accuracy is 0.6257 and log-loss is 0.6265, compared with 0.6931 log-loss for the fold-training base-rate prediction. Cloud9 in series `2843069` receives 6.27 expected rounds on Corrode (actual 2) and 31.86 expected rounds over the series (actual 25). These breakdown inputs are OOF probabilities only; the OOF Parquet is ignored under `data/processed/models/` and is regenerated locally.