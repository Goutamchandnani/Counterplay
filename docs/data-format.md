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

For `team-completed-plantBomb`, the parser marks the round planted and records the available player rows from the event state. If its partial state omits sides, alive flags, or participation status, these come from the round-start state; alive status is then reconciled with preceding `player-killed-player` events in that round. Plant-time positions always come from the plant event itself. With the planter absent, the alive-attacker centroid is used only when every reconstructed alive attacker has a plant-time position and all are within the approved 2,000-unit cohesion radius; otherwise the position/site remains null. Bomb-outcome rounds (`bombDefused` / `bombExploded`) and rounds with a defuse event are also marked planted, even when the plant event itself is absent.

The canonical `first_kill` column marks exactly one kill per round with kill events: the earliest `occurredAt` timestamp wins, with feed/event order breaking equal-time ties (or choosing the first event when timestamps are absent). The raw GRID value remains separately available as `grid_first_kill`, since the feed can repeat the flag or omit it on rounds with kills. `occurredAt` is the envelope timestamp, so event order is the deterministic tie-breaker within an envelope.

In `2843069`, `game-started-round` has the game UUID as its actor ID and `round-N` as its target ID; its game state includes the teams' sides. The `seriesState.games` array is cumulative in full snapshots: the current game is not necessarily at index zero. Track the current game by UUID (from `series-started-game` / `game-started-round`) and select that ID from the state array. The round winner event targets the same `round-N` ID.

A full scan found 29 valid-session round IDs with no `team-won-round`; none had a plant or defuse, and only two had kill events. The `team-won-round` totals across valid games match the final scores in `meta/games.csv`. Treat these as unscored/canceled round records: omit them from valid-game round and event tables, renumber scored rounds consecutively, and retain the original GRID index as `source_round_number`.

At the inspected plant in `2843069`, the event had `includesFullState: true`. Its `seriesState.games[].teams[].players` contained exactly 10 player records, each with a position and `alive` value. The planter's top-level `actor.state.position` was null, but `actor.state.game.position` contained a coordinate. Neither field is an authoritative bomb coordinate or named site, so site labels are explicitly inferred, not GRID-provided.

## Approved plant-site inference

The owner approved this inference policy before parser work:

1. Use the planter's `actor.state.game.position` at the plant event when available.
2. Otherwise, if the planter has a position in the 10-player plant-time snapshot, take the centroid of attackers no farther than 1,500 game units from that snapshot position.
3. If the planter is absent from the snapshot, take the centroid of alive attackers only when every alive attacker is within 2,000 game units of that centroid. If this condition cannot be met, leave the site unknown.
4. Assign the candidate position to its nearest provisional site cluster for that map. Phase 1 builds clusters with DBSCAN using a 1,500-game-unit radius and `min_samples=1`, then orders cluster labels by centroid coordinates for determinism. If the nearest and second-nearest site distances are within 10% (`d2 <= 1.1 * d1`), leave `plant_site` null. Set `plant_site_source` to `inferred` when a candidate was classified and store `plant_site_confidence` as the relative distance margin `(d2 - d1) / d2`; this is a geometric margin, not a calibrated probability.

Store the candidate coordinates as `plant_x` / `plant_y` and the candidate source as `plant_position_source` (`planter_event`, `snapshot_attacker_centroid`, or `alive_attacker_centroid`). These are position proxies, not exact bomb coordinates.

Report null plant-site counts per map in Phase 1 tests; the target is under 2% for each map. These labels are provisional nearest-cluster assignments. In Phase 2, build map site regions using Valorant API callouts together with clustering of plant positions, and test that at least 95% of plants fall inside a site region. Never treat inferred labels as directly observed GRID fields.

The event timestamp is directly available from the envelope. In Corrode round 1, the game clock counted down from 30 seconds during freezetime, then reset to 100 seconds after `round-ended-freezetime` and counted down during live play. Use the active-round clock origin for `t_s` and `plant_time_s`; raw wall-clock differences would include the buy phase. Preserve UTC `occurredAt` separately where useful.

## Ability supplement

`val-ability-supplements/{seriesId}.jsonl.zst` is sorted by `occurred_at`. A row's `grid_event_id` joins to a `player-used-ability` event ID, and `occurred_at` matches its envelope timestamp. Use `in_grid` to distinguish casts represented in GRID. Spatial data is under `interpolated.position` and `interpolated.view`; retain the supplement's `quality` and do not infer ability landing locations. The inspected `2843069` supplement has 2,399 rows.

## Validity and known inspection

`meta/games.csv` has one row per game and includes `session` and `session_valid`; all three `2843069` game rows are session `1` and valid. Keep session validity attached to each game, and exclude invalid sessions from result-integrity assertions without discarding their source rows. The metadata also includes game IDs, map names, team IDs/names, sides, scores, and winner team IDs.

The `2843069` feed scan found 435 kills, 43 plants, 17 defuses, and 5 bomb explosions. These are inspection counts, not expected constants for parser tests. Never commit the GRID repository, source extracts, or derived GRID data to this project.