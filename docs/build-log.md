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