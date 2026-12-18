"""Lifespan-loaded processed tables and out-of-fold predictions."""

from dataclasses import dataclass, field
import os
from pathlib import Path

import polars as pl


PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
TABLE_FILES = {
    "series": "series.parquet",
    "games": "games.parquet",
    "rounds": "rounds.parquet",
    "kills": "kills.parquet",
    "plant_snapshots": "plant_snapshots.parquet",
    "player_events": "player_events.parquet",
    "economy": "economy.parquet",
}
OOF_FILES = {
    "pre_round_oof": "pre_round_oof.parquet",
    "in_round_oof": "in_round_oof.parquet",
}


def configured_data_dir() -> Path:
    configured_dir = os.environ.get("COUNTERPLAY_DATA_DIR")
    processed_dir = (
        Path(configured_dir).expanduser() if configured_dir else PROCESSED_DATA_DIR
    )
    return processed_dir if processed_dir.is_absolute() else PROJECT_ROOT / processed_dir


@dataclass
class ApiDataStore:
    series: pl.DataFrame | None = None
    games: pl.DataFrame | None = None
    rounds: pl.DataFrame | None = None
    kills: pl.DataFrame | None = None
    plant_snapshots: pl.DataFrame | None = None
    player_events: pl.DataFrame | None = None
    economy: pl.DataFrame | None = None
    pre_round_oof: pl.DataFrame | None = None
    in_round_oof: pl.DataFrame | None = None
    load_errors: dict[str, str] = field(default_factory=dict)

    @property
    def processed_inputs_loaded(self) -> bool:
        return all(getattr(self, name) is not None for name in TABLE_FILES)

    @property
    def oof_artifacts_loaded(self) -> bool:
        return all(getattr(self, name) is not None for name in OOF_FILES)

    @property
    def ready(self) -> bool:
        return self.processed_inputs_loaded and self.oof_artifacts_loaded

    @property
    def missing_inputs(self) -> list[str]:
        missing = [
            path
            for name, path in TABLE_FILES.items()
            if getattr(self, name) is None
        ]
        missing.extend(
            f"models/{path}"
            for name, path in OOF_FILES.items()
            if getattr(self, name) is None
        )
        return missing


def load_data_store(processed_dir: Path | None = None) -> ApiDataStore:
    """Read each API input once, recording missing or unreadable files."""
    if processed_dir is None:
        processed_dir = configured_data_dir()

    frames: dict[str, pl.DataFrame | None] = {}
    errors = {}
    for name, filename in TABLE_FILES.items():
        path = processed_dir / filename
        try:
            frames[name] = pl.read_parquet(path) if path.is_file() else None
        except (OSError, pl.exceptions.PolarsError) as exc:
            frames[name] = None
            errors[filename] = str(exc)
    for name, filename in OOF_FILES.items():
        path = processed_dir / "models" / filename
        label = f"models/{filename}"
        try:
            frames[name] = pl.read_parquet(path) if path.is_file() else None
        except (OSError, pl.exceptions.PolarsError) as exc:
            frames[name] = None
            errors[label] = str(exc)
    return ApiDataStore(**frames, load_errors=errors)