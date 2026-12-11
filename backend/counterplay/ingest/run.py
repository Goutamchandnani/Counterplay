"""Command-line entry point for GRID ingestion."""

import argparse
from pathlib import Path
import time

from counterplay.ingest.parse import parse_series


TABLE_NAMES = (
    "series",
    "games",
    "rounds",
    "kills",
    "casts",
    "plant_snapshots",
    "economy",
)


def _default_output_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "processed"


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse a GRID VALORANT series into Parquet tables.")
    parser.add_argument("--series", required=True, help="GRID series ID to parse")
    parser.add_argument("--output-dir", type=Path, default=_default_output_dir())
    args = parser.parse_args()

    started = time.perf_counter()
    tables = parse_series(args.series)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    total_size = 0
    for name in TABLE_NAMES:
        path = args.output_dir / f"{name}.parquet"
        tables[name].write_parquet(path)
        total_size += path.stat().st_size
        print(f"{name}: {tables[name].height} rows")

    elapsed = time.perf_counter() - started
    print(f"Elapsed: {elapsed:.2f} seconds")
    print(f"Processed size: {total_size / (1024 * 1024):.2f} MiB")


if __name__ == "__main__":
    main()