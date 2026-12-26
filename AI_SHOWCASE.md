# Counterplay — AI-Powered Workflow Showcase

**Counterplay — VALORANT Tactical Scouting, Plan Stress-Testing & Adherence**

Live: [counterplayy.vercel.app](https://counterplayy.vercel.app) · Repository: [Goutamchandnani/Counterplay](https://github.com/Goutamchandnani/Counterplay)

I built Counterplay for the Cloud9 × JetBrains “Sky’s The Limit” 2026 hackathon to help coaches connect a series result to a tactical adjustment, test that plan against historical rounds, and check whether the team followed it. The app turns that workflow into three connected views: Series Breakdown, Plan Stress-Test, and Adherence.

## How I used JetBrains tools

- **PyCharm** was my primary IDE for the Python data and analytics pipeline: streaming GRID input with `zstandard`, processing with Polars and DuckDB, training with scikit-learn, using SciPy for statistical calculations, and building the FastAPI backend. I used it to run and debug the backend’s 201-test pytest suite.
- **JetBrains Junie** helped implement and self-review work phase by phase, with the phase gates and decisions recorded in [`docs/build-log.md`](docs/build-log.md). The work spans tagged checkpoints from `phase-0` through `phase-9`, with `.1` follow-up tags where review fixes were needed; published tags were not moved.
- **JetBrains Air plugin** helped me orchestrate and monitor coding sessions across phases. It was especially convenient when my MacBook wasn’t with me: I could access the sessions, see what was going on, and keep the work moving smoothly and efficiently from anywhere.

## Engineering discipline behind the result

I treated data provenance and evaluation boundaries as product requirements, not just implementation details:

- [`scripts/fit_site_regions.py`](scripts/fit_site_regions.py) deterministically fits reviewable site-region geometry from processed plant positions. During the Ascent containment investigation, I tried a training-only radius-scale experiment, rejected it when held-out containment worsened, and restored the documented `1.12` scale rather than tuning circles to rescue the result.
- The pre-round win-probability model uses five-fold `GroupKFold` splits by game and out-of-fold predictions. The in-round model also uses game-grouped folds and monotonic constraints on attackers and defenders alive, so additional attackers alive cannot lower the modeled attacker win probability.
- The Stress-Test applies a strict historical cutoff when a selected series is supplied: candidate games must start before that series’ earliest valid game. It uses observed event and snapshot positions rather than inventing continuous paths or ability landing points.
- Adherence reports each evidence-backed rule as `met`, `missed`, or `not_applicable`, with applicable denominators and observed evidence kept explicit.
- Raw GRID input and processed Parquet/OOF artifacts are not committed to Git. The deployed backend reads the processed artifacts from a private Hugging Face Dataset at runtime and caches them on its Railway volume.

## Verified project state

The recorded final Phase 9 checks passed: **201 backend pytest tests** and **14 frontend Vitest tests**, with frontend lint, type-check, and production build checks also passing. The repository includes committed `.idea/`, `.junie/`, and `.air/` workflow files alongside the phase-by-phase [`docs/build-log.md`](docs/build-log.md), which records implementation decisions, validation, review findings, and limitations.