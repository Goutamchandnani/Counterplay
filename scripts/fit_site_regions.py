"""Fit reviewable named site circles from local processed plant positions."""

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from sklearn.cluster import DBSCAN


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAPS_DIR = PROJECT_ROOT / "data" / "maps"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SITE_REGIONS_DIR = MAPS_DIR / "site-regions"
CLUSTER_EPSILON = 1500.0
HELDOUT_MODULUS = 5
MIN_RADIUS = 1200.0
RADIUS_SCALE = 1.12
ANCHORED_MAPS = {"bind", "icebox"}
RADIUS_OVERRIDES = {
    ("bind", "B"): 1250.0,
    ("icebox", "A"): 2070.0,
    ("icebox", "B"): 2040.0,
}
COORDINATE_SYSTEM = "Valorant game-space x/y units; matches Valorant API callout locations."


def _held_out(series_id: str) -> bool:
    digest_prefix = hashlib.sha256(str(series_id).encode("utf-8")).hexdigest()[:8]
    return int(digest_prefix, 16) % HELDOUT_MODULUS == 0


def _map_callouts(map_name: str, api_maps: list[dict[str, Any]]) -> dict[str, tuple[float, float]]:
    matches = [
        map_data
        for map_data in api_maps
        if str(map_data.get("displayName", "")).casefold() == map_name.casefold()
        and isinstance(map_data.get("callouts"), list)
    ]
    if not matches:
        raise ValueError(f"No cached API callouts for {map_name}")
    callout_sets = []
    for map_data in matches:
        sites = {}
        for callout in map_data["callouts"]:
            if callout.get("regionName") != "Site":
                continue
            site_name = callout.get("superRegionName")
            location = callout.get("location") or {}
            if not isinstance(site_name, str) or not site_name:
                continue
            try:
                point = (float(location["x"]), float(location["y"]))
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"Invalid {map_name} {site_name} API Site callout") from exc
            if not all(math.isfinite(value) for value in point):
                raise ValueError(f"Non-finite {map_name} {site_name} API Site callout")
            if site_name in sites and sites[site_name] != point:
                raise ValueError(f"Conflicting API Site callouts for {map_name} {site_name}")
            sites[site_name] = point
        if sites:
            callout_sets.append(sites)
    unique_sets = {tuple(sorted(sites.items())) for sites in callout_sets}
    if len(unique_sets) != 1:
        raise ValueError(f"Conflicting cached API callouts for {map_name}")
    return dict(next(iter(callout_sets)))


def _plant_positions(processed_dir: Path) -> dict[str, list[dict[str, Any]]]:
    rounds_path = processed_dir / "rounds.parquet"
    games_path = processed_dir / "games.parquet"
    if not rounds_path.is_file() or not games_path.is_file():
        raise FileNotFoundError(
            f"Processed rounds and games are required; run ingest first in {processed_dir}"
        )

    rounds = pl.read_parquet(rounds_path)
    games = pl.read_parquet(games_path).select(
        "game_id", "session", "map", "session_valid"
    )
    rows = (
        rounds.filter(
            pl.col("planted_before_outcome")
            & pl.col("plant_x").is_not_null()
            & pl.col("plant_y").is_not_null()
        )
        .join(games, on=["game_id", "session"], how="inner", validate="m:1")
        .filter(pl.col("session_valid") == True)  # noqa: E712
        .select(
            "map",
            "series_id",
            "game_id",
            "session",
            "round_number",
            "plant_x",
            "plant_y",
        )
        .to_dicts()
    )
    positions: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        map_name = row["map"]
        if not isinstance(map_name, str) or not map_name:
            continue
        point = (float(row["plant_x"]), float(row["plant_y"]))
        if not all(math.isfinite(value) for value in point):
            continue
        row["plant_x"], row["plant_y"] = point
        positions.setdefault(map_name.casefold(), []).append(row)
    return positions


def _cluster_points(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ordered = sorted(
        points,
        key=lambda row: (
            row["plant_x"],
            row["plant_y"],
            str(row["series_id"]),
            str(row["game_id"]),
            int(row["session"]),
            int(row["round_number"]),
        ),
    )
    coordinates = np.asarray(
        [(row["plant_x"], row["plant_y"]) for row in ordered], dtype=np.float64
    )
    labels = DBSCAN(eps=CLUSTER_EPSILON, min_samples=1).fit_predict(coordinates)
    clusters = []
    for label in sorted(set(int(value) for value in labels)):
        members = [
            row for row, cluster_label in zip(ordered, labels) if cluster_label == label
        ]
        center = (
            float(np.mean([row["plant_x"] for row in members], dtype=np.float64)),
            float(np.mean([row["plant_y"] for row in members], dtype=np.float64)),
        )
        clusters.append({"center": center, "members": members})
    return clusters


def _match_clusters_to_sites(
    clusters: list[dict[str, Any]], callouts: dict[str, tuple[float, float]]
) -> dict[str, dict[str, Any]]:
    sites = sorted(callouts)
    if len(clusters) < len(sites):
        raise ValueError(
            f"Found {len(clusters)} plant clusters for {len(sites)} API sites"
        )
    candidates = []
    for assignment in itertools.permutations(clusters, len(sites)):
        total_distance = sum(
            math.dist(assignment[index]["center"], callouts[site])
            for index, site in enumerate(sites)
        )
        stable_key = tuple(
            (assignment[index]["center"][0], assignment[index]["center"][1])
            for index in range(len(sites))
        )
        candidates.append((total_distance, stable_key, assignment))
    _, _, best_assignment = min(candidates, key=lambda item: (item[0], item[1]))
    return {site: best_assignment[index] for index, site in enumerate(sites)}


def _fit_region(
    map_name: str,
    site: str,
    cluster: dict[str, Any],
    callout: tuple[float, float],
) -> dict[str, Any]:
    map_key = map_name.casefold()
    center = callout if map_key in ANCHORED_MAPS else cluster["center"]
    distances = [
        math.dist((point["plant_x"], point["plant_y"]), center)
        for point in cluster["members"]
    ]
    radius = max(MIN_RADIUS, RADIUS_SCALE * float(np.percentile(distances, 95)))
    radius = round(radius, 1)
    radius = RADIUS_OVERRIDES.get((map_key, site), radius)
    output_center = list(callout) if map_key in ANCHORED_MAPS else [
        round(center[0], 1),
        round(center[1], 1),
    ]
    return {
        "site": site,
        "shape": "circle",
        "center": output_center,
        "radius": radius,
        "callout_location": [callout[0], callout[1]],
    }


def fit_site_regions(
    processed_dir: Path = PROCESSED_DIR,
    maps_dir: Path = MAPS_DIR,
) -> dict[str, dict[str, Any]]:
    """Return deterministic region JSON objects fitted from local Parquet data."""
    try:
        api_payload = json.loads(
            (maps_dir / "valorant-api-maps.json").read_text(encoding="utf-8")
        )
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid cached Valorant API data in {maps_dir}") from exc
    api_maps = api_payload.get("data") if isinstance(api_payload, dict) else None
    if not isinstance(api_maps, list):
        raise ValueError("Cached Valorant API response has no data array")

    region_files = sorted((maps_dir / "site-regions").glob("*.json"))
    if not region_files:
        raise FileNotFoundError(
            f"No site-region map manifest in {maps_dir / 'site-regions'}"
        )
    positions_by_map = _plant_positions(processed_dir)
    generated = {}
    for region_path in region_files:
        try:
            existing = json.loads(region_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid site-region map manifest: {region_path}") from exc
        map_name = existing.get("map") if isinstance(existing, dict) else None
        if not isinstance(map_name, str) or not map_name:
            raise ValueError(f"Site-region map file has no map name: {region_path}")
        map_points = positions_by_map.get(map_name.casefold(), [])
        training_points = [
            point for point in map_points if not _held_out(str(point["series_id"]))
        ]
        if not training_points:
            raise ValueError(f"No training plant positions available for {map_name}")
        callouts = _map_callouts(map_name, api_maps)
        clusters = _cluster_points(training_points)
        clusters_by_site = _match_clusters_to_sites(clusters, callouts)
        regions = [
            _fit_region(map_name, site, clusters_by_site[site], callouts[site])
            for site in sorted(callouts)
        ]
        generated[region_path.name] = {
            "map": map_name,
            "coordinate_system": COORDINATE_SYSTEM,
            "method": (
                "Use valid-session rounds with planted_before_outcome=true and finite "
                "positions. Hold out a series "
                "when int(SHA-256(series_id)[:8], 16) modulo 5 is zero. Cluster remaining "
                "positions with DBSCAN(eps=1500, min_samples=1), then assign distinct "
                "clusters to API Site callouts by minimum total center distance. Non-anchor "
                "site centers are cluster centroids rounded to one decimal. Radius is "
                f"max(1200, {RADIUS_SCALE:g} times the training-cluster "
                "95th-percentile radial distance), rounded to one decimal. Bind and Icebox centers "
                "use API Site callout anchors. "
                "Bind B radius is fixed at 1250; Icebox A at 2070; Icebox B retains its "
                "existing 2040 radius without widening. Raw plant points are not stored."
            ),
            "regions": regions,
        }
    return generated


def serialize_region_data(region_data: dict[str, Any]) -> str:
    return json.dumps(region_data, ensure_ascii=False, indent=2) + "\n"


def write_site_regions(
    region_data: dict[str, dict[str, Any]], output_dir: Path = SITE_REGIONS_DIR
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, payload in sorted(region_data.items()):
        (output_dir / filename).write_text(serialize_region_data(payload), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fit named site regions from local processed plant positions."
    )
    parser.add_argument("--processed-dir", type=Path, default=PROCESSED_DIR)
    parser.add_argument("--maps-dir", type=Path, default=MAPS_DIR)
    parser.add_argument("--output-dir", type=Path, default=SITE_REGIONS_DIR)
    args = parser.parse_args()
    generated = fit_site_regions(args.processed_dir, args.maps_dir)
    write_site_regions(generated, args.output_dir)
    print(f"Wrote {len(generated)} site-region files to {args.output_dir}")


if __name__ == "__main__":
    main()