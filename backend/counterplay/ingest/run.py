"""Command-line entry point for GRID ingestion."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
import csv
import os
from pathlib import Path
import tempfile
import time

import polars as pl
import pyarrow.parquet as pq

from counterplay.config import data_dir
from counterplay.ingest.parse import ROUNDS_SCHEMA, parse_series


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


def _default_output_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "data" / "processed"


def _series_ids(root: Path) -> list[str]:
    with (root / "val" / "series.csv").open(newline="", encoding="utf-8") as stream:
        return [str(row["series_id"]) for row in csv.DictReader(stream)]


def _parse_worker(arguments: tuple[str, str]) -> dict[str, pl.DataFrame]:
    series_id, root = arguments
    return parse_series(series_id, Path(root))


def _print_plant_position_counts(
    round_frames: list[pl.DataFrame], game_rows: list[dict[str, object]]
) -> None:
    games_by_key = {
        (str(game["game_id"]), int(game["session"])): game
        for game in game_rows
    }
    sources = (
        "planter_event",
        "snapshot_planter",
        "defuser_start",
        "defuser_event",
        "spike_event",
        "alive_attacker_centroid",
        "unresolved",
    )
    totals = Counter()
    by_map = defaultdict(Counter)
    plant_counts = {
        population: Counter()
        for population in ("all", "valid")
    }
    for frame in round_frames:
        for row in frame.select(
            "game_id",
            "session",
            "planted",
            "planted_before_outcome",
            "plant_time_s",
            "round_end_s",
            "plant_x",
            "plant_y",
            "plant_position_source",
            "plant_site_source",
        ).to_dicts():
            if not row["planted"]:
                continue
            game = games_by_key.get((row["game_id"], row["session"]), {})
            populations = ["all"]
            if game.get("session_valid"):
                populations.append("valid")
            for population in populations:
                counts = plant_counts[population]
                counts["raw"] += 1
                if row["planted_before_outcome"]:
                    counts["before_outcome"] += 1
                if row["plant_time_s"] is None or row["round_end_s"] is None:
                    counts["missing_timing"] += 1
                elif row["plant_time_s"] > row["round_end_s"]:
                    counts["after_outcome"] += 1
                elif row["plant_time_s"] == row["round_end_s"]:
                    counts["at_outcome"] += 1
            if not row["planted_before_outcome"]:
                continue
            map_name = str(game.get("map") or "unknown")
            has_position = row["plant_x"] is not None and row["plant_y"] is not None
            source = row["plant_position_source"] if has_position else "unresolved"
            source = source or "unresolved"
            totals[source] += 1
            by_map[map_name][source] += 1
            if row["plant_site_source"] == "centroid_rejected":
                by_map[map_name]["centroid_rejected"] += 1

    for population, counts in plant_counts.items():
        print(
            f"Plant rounds ({population} sessions): raw feed={counts['raw']}, "
            f"before outcome={counts['before_outcome']}, "
            f"after outcome={counts['after_outcome']}, "
            f"at outcome={counts['at_outcome']}, "
            f"missing timing={counts['missing_timing']}"
        )
    print("Plant position sources (plants before outcome):")
    for source in sources:
        print(f"  {source}: {totals[source]}")
    for source in sorted(set(totals) - set(sources)):
        print(f"  {source}: {totals[source]}")
    for map_name in sorted(by_map):
        counts = ", ".join(
            f"{source}={by_map[map_name][source]}"
            for source in (*sources, "centroid_rejected")
        )
        print(f"  {map_name}: {counts}")


def _append_frame(
    name: str,
    frame: pl.DataFrame,
    temporary_dir: Path,
    writers: dict[str, pq.ParquetWriter],
) -> None:
    table = frame.to_arrow()
    if name not in writers:
        writers[name] = pq.ParquetWriter(
            temporary_dir / f"{name}.parquet", table.schema, compression="zstd"
        )
    if frame.height:
        writers[name].write_table(table)


def _write_full_ingest(root: Path, output_dir: Path, workers: int) -> tuple[dict[str, int], int]:
    series_ids = _series_ids(root)
    if not series_ids:
        raise ValueError(f"No series found in {root / 'val' / 'series.csv'}")
    row_counts = defaultdict(int)
    round_frames = []
    game_rows = []
    output_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=".ingest-", dir=output_dir) as temp_name:
        temporary_dir = Path(temp_name)
        writers = {}
        round_writer = None
        try:
            series_iterator = iter(series_ids)
            pending = {}
            max_outstanding = max(workers * 2, workers)
            with ProcessPoolExecutor(max_workers=workers) as executor:
                for _ in range(min(max_outstanding, len(series_ids))):
                    series_id = next(series_iterator)
                    future = executor.submit(_parse_worker, (series_id, str(root)))
                    pending[future] = series_id

                while pending:
                    done, _ = wait(pending, return_when=FIRST_COMPLETED)
                    for future in done:
                        series_id = pending.pop(future)
                        tables = future.result()
                        game_rows.extend(tables["games"].to_dicts())
                        round_frames.append(tables["rounds"])
                        for name in TABLE_NAMES:
                            if name == "rounds":
                                continue
                            frame = tables[name]
                            _append_frame(name, frame, temporary_dir, writers)
                            row_counts[name] += frame.height

                    done.clear()
                    while len(pending) < max_outstanding:
                        try:
                            series_id = next(series_iterator)
                        except StopIteration:
                            break
                        future = executor.submit(_parse_worker, (series_id, str(root)))
                        pending[future] = series_id

            _print_plant_position_counts(round_frames, game_rows)
            for frame in round_frames:
                if round_writer is None:
                    schema = frame.to_arrow().schema
                    round_writer = pq.ParquetWriter(
                        temporary_dir / "rounds.parquet", schema, compression="zstd"
                    )
                if frame.height:
                    round_writer.write_table(frame.to_arrow())
                row_counts["rounds"] += frame.height
            if round_writer is None:
                empty_rounds = pl.DataFrame(schema=ROUNDS_SCHEMA)
                round_writer = pq.ParquetWriter(
                    temporary_dir / "rounds.parquet", empty_rounds.to_arrow().schema, compression="zstd"
                )
            round_writer.close()
            round_writer = None
        finally:
            if round_writer is not None:
                round_writer.close()
            for writer in writers.values():
                writer.close()

        for name in TABLE_NAMES:
            temporary_path = temporary_dir / f"{name}.parquet"
            if not temporary_path.is_file():
                raise RuntimeError(f"Ingest did not produce {name}.parquet")
            os.replace(temporary_path, output_dir / temporary_path.name)

    total_size = sum((output_dir / f"{name}.parquet").stat().st_size for name in TABLE_NAMES)
    return dict(row_counts), total_size


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse a GRID VALORANT series into Parquet tables.")
    parser.add_argument("--series", help="Parse only this GRID series ID; omit to ingest all series")
    parser.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--output-dir", type=Path, default=_default_output_dir())
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be at least 1")

    started = time.perf_counter()
    if args.series:
        tables = parse_series(args.series)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        row_counts = {}
        total_size = 0
        for name in TABLE_NAMES:
            path = args.output_dir / f"{name}.parquet"
            tables[name].write_parquet(path, compression="zstd")
            row_counts[name] = tables[name].height
            total_size += path.stat().st_size
    else:
        row_counts, total_size = _write_full_ingest(data_dir(), args.output_dir, args.workers)

    for name in TABLE_NAMES:
        print(f"{name}: {row_counts.get(name, 0)} rows")

    elapsed = time.perf_counter() - started
    print(f"Elapsed: {elapsed:.2f} seconds")
    print(f"Processed size: {total_size / (1024 * 1024):.2f} MiB")
    print(f"Elapsed target (<30 minutes): {'met' if elapsed < 30 * 60 else 'missed'}")
    print(f"Size target (<2 GiB): {'met' if total_size < 2 * 1024**3 else 'missed'}")


if __name__ == "__main__":
    main()