from pathlib import Path

import polars as pl
import pytest


TABLE_NAMES = (
    "series",
    "games",
    "rounds",
    "kills",
    "casts",
    "plant_snapshots",
    "economy",
)


@pytest.fixture(scope="session")
def processed_tables():
    processed_dir = Path(__file__).resolve().parents[2] / "data" / "processed"
    missing = [name for name in TABLE_NAMES if not (processed_dir / f"{name}.parquet").is_file()]
    if missing:
        pytest.fail(
            f"run ingest first; missing processed tables: {', '.join(missing)}",
            pytrace=False,
        )
    return {
        name: pl.read_parquet(processed_dir / f"{name}.parquet") for name in TABLE_NAMES
    }