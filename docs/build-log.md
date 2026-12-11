# Build log

## Phase 0 — project setup

- **Asked:** Create the project skeleton described in `AGENTS.md` and wait for approval before later phases.
- **Built by:** Junie (`gpt-6-luna`).
- **Reviewed by:** Pending external review by Claude Opus 5.5, a different model as requested. A ready-to-paste review prompt will be provided at the phase checkpoint.
- **Did:** Added the Python package structure and configuration, required data exclusions and pre-commit guard, MIT license, README stub, map data placeholder, build log, and React/TypeScript frontend scaffold.
- **Owner changes:** None reported during Phase 0.
- **Verification:** `cd backend && uv run pytest` passed (4 tests); `cd frontend && npm run build` succeeded; `sh scripts/check-no-data.sh` and `git diff --cached --check` passed; no prohibited data files are staged.
- **Problems or targets missed:** Removed generated `backend/counterplay.egg-info/` from staging and ignored it, corrected the duplicate IntelliJ module entry and roots, and removed the extra blank line at the end of `AGENTS.md`. No Phase 0 targets missed.