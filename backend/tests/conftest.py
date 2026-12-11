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
    "round_start_players",
    "player_events",
)
PROCESSED_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "processed"


def pytest_collection_modifyitems(items):
    missing = [
        name
        for name in TABLE_NAMES
        if not (PROCESSED_DATA_DIR / f"{name}.parquet").is_file()
    ]
    if not missing:
        return

    skip = pytest.mark.skip(
        reason=f"run ingest first; missing processed tables: {', '.join(missing)}"
    )
    for item in items:
        if item.get_closest_marker("requires_data"):
            item.add_marker(skip)


@pytest.fixture(scope="session")
def processed_tables():
    missing = [
        name
        for name in TABLE_NAMES
        if not (PROCESSED_DATA_DIR / f"{name}.parquet").is_file()
    ]
    if missing:
        pytest.fail(
            f"run ingest first; missing processed tables: {', '.join(missing)}",
            pytrace=False,
        )
    return {
        name: pl.read_parquet(PROCESSED_DATA_DIR / f"{name}.parquet")
        for name in TABLE_NAMES
    }