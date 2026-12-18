"""Offline Valorant map transforms and named site-region geometry."""

from dataclasses import dataclass
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import re
import struct
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _configured_maps_dir() -> Path:
    configured_dir = os.environ.get("COUNTERPLAY_MAPS_DIR")
    maps_dir = (
        Path(configured_dir).expanduser()
        if configured_dir
        else PROJECT_ROOT / "data" / "maps"
    )
    return maps_dir if maps_dir.is_absolute() else PROJECT_ROOT / maps_dir


MAPS_DIR = _configured_maps_dir()
API_MAPS_PATH = MAPS_DIR / "valorant-api-maps.json"
SITE_REGIONS_DIR = MAPS_DIR / "site-regions"


@dataclass(frozen=True)
class SiteRegion:
    site: str
    center_x: float
    center_y: float
    radius: float
    callout_x: float
    callout_y: float


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _has_transform(map_data: dict[str, Any]) -> bool:
    fields = ("xMultiplier", "yMultiplier", "xScalarToAdd", "yScalarToAdd")
    try:
        values = tuple(float(map_data[field]) for field in fields)
    except (KeyError, TypeError, ValueError):
        return False
    return all(math.isfinite(value) for value in values) and any(values[:2])


@lru_cache(maxsize=1)
def _api_maps() -> dict[str, dict[str, Any]]:
    if not API_MAPS_PATH.is_file():
        raise FileNotFoundError(f"Valorant map cache is missing: {API_MAPS_PATH}")
    try:
        payload = json.loads(API_MAPS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid Valorant map cache: {API_MAPS_PATH}") from exc
    maps = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(maps, list):
        raise ValueError(f"Valorant map cache has no data array: {API_MAPS_PATH}")
    result = {}
    for map_data in maps:
        name = map_data.get("displayName") if isinstance(map_data, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Valorant map cache contains an entry without a displayName")
        key = _key(name)
        if key in result:
            previous = result[key]
            if _has_transform(map_data) and not _has_transform(previous):
                result[key] = map_data
            elif _has_transform(map_data) and _has_transform(previous):
                fields = ("xMultiplier", "yMultiplier", "xScalarToAdd", "yScalarToAdd")
                if tuple(map_data.get(field) for field in fields) != tuple(
                    previous.get(field) for field in fields
                ):
                    raise ValueError(f"Conflicting map transforms for duplicate name: {name}")
            continue
        result[key] = map_data
    return result


def _map_data(map_name: str) -> dict[str, Any]:
    if not isinstance(map_name, str) or not map_name.strip():
        raise ValueError("Map name must be a non-empty string")
    map_data = _api_maps().get(_key(map_name))
    if map_data is None:
        raise ValueError(f"Unknown map name: {map_name}")
    return map_data


def supported_maps() -> tuple[str, ...]:
    """Return canonical names with both cached metadata and site geometry."""
    names = []
    for path in sorted(SITE_REGIONS_DIR.glob("*.json")):
        try:
            region_data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Invalid site-region cache: {path}") from exc
        name = region_data.get("map") if isinstance(region_data, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Site-region cache has no map name: {path}")
        _map_data(name)
        names.append(name)
    return tuple(names)


def minimap_path(map_name: str) -> Path:
    map_data = _map_data(map_name)
    relative_path = map_data.get("cachedMinimap")
    if not isinstance(relative_path, str) or not relative_path:
        raise ValueError(f"No cached minimap is recorded for {map_data['displayName']}")
    path = (MAPS_DIR / relative_path).resolve()
    if not path.is_relative_to(MAPS_DIR.resolve()):
        raise ValueError(f"Minimap path escapes the cache directory: {relative_path}")
    if not path.is_file():
        raise FileNotFoundError(f"Cached minimap is missing: {path}")
    return path


@lru_cache(maxsize=32)
def minimap_dimensions(map_name: str) -> tuple[int, int]:
    """Read PNG width and height without a rendering dependency."""
    path = minimap_path(map_name)
    with path.open("rb") as stream:
        header = stream.read(24)
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Cached minimap is not a valid PNG: {path}")
    width, height = struct.unpack(">II", header[16:24])
    if not width or not height:
        raise ValueError(f"Cached minimap has invalid dimensions: {path}")
    return width, height


def cached_map_metadata(map_name: str) -> dict[str, Any]:
    """Return canonical transform, named regions, and dimensions from local cache."""
    map_data = _map_data(map_name)
    canonical_name = map_data["displayName"]
    regions = site_regions(canonical_name)
    width, height = minimap_dimensions(canonical_name)
    try:
        transform = {
            "x_multiplier": float(map_data["xMultiplier"]),
            "y_multiplier": float(map_data["yMultiplier"]),
            "x_scalar_to_add": float(map_data["xScalarToAdd"]),
            "y_scalar_to_add": float(map_data["yScalarToAdd"]),
            "axes_swapped": True,
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Map transform is incomplete for {canonical_name}") from exc
    return {
        "map_name": canonical_name,
        "uuid": map_data.get("uuid"),
        "transform": transform,
        "site_regions": [
            {
                "site": region.site,
                "center_x": region.center_x,
                "center_y": region.center_y,
                "radius": region.radius,
                "callout_x": region.callout_x,
                "callout_y": region.callout_y,
            }
            for region in regions
        ],
        "width": width,
        "height": height,
    }


def game_to_minimap(x: float, y: float, map_name: str) -> tuple[float, float]:
    """Convert game-space coordinates to top-left-origin minimap pixels.

    The API transform first yields normalized image coordinates; the cached
    minimap's PNG dimensions scale those coordinates to pixel positions.
    Coordinates outside the image are returned unchanged rather than clamped.
    """
    try:
        game_x, game_y = float(x), float(y)
    except (TypeError, ValueError) as exc:
        raise ValueError("Game coordinates must be finite numbers") from exc
    if not math.isfinite(game_x) or not math.isfinite(game_y):
        raise ValueError("Game coordinates must be finite numbers")

    map_data = _map_data(map_name)
    try:
        normalized_x = game_y * float(map_data["xMultiplier"]) + float(
            map_data["xScalarToAdd"]
        )
        normalized_y = game_x * float(map_data["yMultiplier"]) + float(
            map_data["yScalarToAdd"]
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Map transform is incomplete for {map_data['displayName']}") from exc
    if not math.isfinite(normalized_x) or not math.isfinite(normalized_y):
        raise ValueError(f"Map transform is invalid for {map_data['displayName']}")
    width, height = minimap_dimensions(map_data["displayName"])
    return normalized_x * width, normalized_y * height


@lru_cache(maxsize=32)
def site_regions(map_name: str) -> tuple[SiteRegion, ...]:
    """Load a map's reviewable circles from the committed local geometry cache."""
    map_data = _map_data(map_name)
    path = SITE_REGIONS_DIR / f"{_slug(map_data['displayName'])}.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"No named site regions are cached for {map_data['displayName']}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid site-region cache: {path}") from exc
    if not isinstance(payload, dict) or _key(str(payload.get("map", ""))) != _key(
        map_data["displayName"]
    ):
        raise ValueError(f"Site-region map name does not match {map_data['displayName']}")
    raw_regions = payload.get("regions")
    if not isinstance(raw_regions, list) or not raw_regions:
        raise ValueError(f"No site regions are defined for {map_data['displayName']}")

    regions = []
    seen_sites = set()
    for raw_region in raw_regions:
        if not isinstance(raw_region, dict) or raw_region.get("shape") != "circle":
            raise ValueError(f"Unsupported site geometry in {path}")
        site = raw_region.get("site")
        center = raw_region.get("center")
        callout = raw_region.get("callout_location")
        if not isinstance(site, str) or not site.strip() or site in seen_sites:
            raise ValueError(f"Invalid or duplicate site name in {path}")
        if not isinstance(center, list) or len(center) != 2:
            raise ValueError(f"Invalid circle center for {site} in {path}")
        if not isinstance(callout, list) or len(callout) != 2:
            raise ValueError(f"Invalid callout anchor for {site} in {path}")
        try:
            center_x, center_y = float(center[0]), float(center[1])
            callout_x, callout_y = float(callout[0]), float(callout[1])
            radius = float(raw_region["radius"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid numeric geometry for {site} in {path}") from exc
        if not all(math.isfinite(value) for value in (center_x, center_y, callout_x, callout_y, radius)):
            raise ValueError(f"Non-finite site geometry for {site} in {path}")
        if radius <= 0:
            raise ValueError(f"Site region radius must be positive for {site} in {path}")
        seen_sites.add(site)
        regions.append(SiteRegion(site, center_x, center_y, radius, callout_x, callout_y))
    return tuple(regions)


def sites_containing_position(x: float, y: float, map_name: str) -> tuple[str, ...]:
    """Return named circles containing a game-space position, in site order."""
    point_x, point_y = _finite_point(x, y)
    return tuple(
        region.site
        for region in site_regions(map_name)
        if math.hypot(point_x - region.center_x, point_y - region.center_y) <= region.radius
    )


def inside_named_site_region(x: float, y: float, map_name: str) -> bool:
    """Return whether a game-space position falls in any named region."""
    return bool(sites_containing_position(x, y, map_name))


def assign_named_site(
    x: float | None, y: float | None, map_name: str, ambiguity_ratio: float = 1.1
) -> tuple[str | None, float | None]:
    """Assign the nearest site, but give out-of-region assignments low confidence."""
    if x is None or y is None:
        return None, None
    point_x, point_y = _finite_point(x, y)
    ratio = float(ambiguity_ratio)
    if not math.isfinite(ratio) or ratio < 1:
        raise ValueError("ambiguity_ratio must be finite and at least 1")
    regions = site_regions(map_name)
    distances = sorted(
        (
            math.hypot(point_x - region.center_x, point_y - region.center_y),
            region.site,
        )
        for region in regions
    )
    nearest_distance, nearest_site = distances[0]
    if len(distances) == 1:
        confidence = (
            1.0
            if any(
                math.hypot(point_x - region.center_x, point_y - region.center_y)
                <= region.radius
                for region in regions
            )
            else 0.0
        )
        return nearest_site, confidence
    second_distance = distances[1][0]
    confidence = (
        (second_distance - nearest_distance) / second_distance
        if second_distance > 0
        else 0.0
    )
    if second_distance <= ratio * nearest_distance:
        return None, confidence
    if not any(
        math.hypot(point_x - region.center_x, point_y - region.center_y) <= region.radius
        for region in regions
    ):
        return nearest_site, 0.0
    return nearest_site, confidence


def assign_centroid_site(
    x: float,
    y: float,
    map_name: str,
    tolerance: float = 300.0,
    ambiguity_ratio: float = 1.1,
) -> tuple[str | None, float | None, bool]:
    """Assign a centroid only when it is in or close to a named site region."""
    point_x, point_y = _finite_point(x, y)
    tolerance = float(tolerance)
    ratio = float(ambiguity_ratio)
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be finite and non-negative")
    if not math.isfinite(ratio) or ratio < 1:
        raise ValueError("ambiguity_ratio must be finite and at least 1")

    regions = site_regions(map_name)
    eligible = []
    for region in regions:
        distance = math.hypot(point_x - region.center_x, point_y - region.center_y)
        if distance <= region.radius + tolerance:
            eligible.append((distance, region.site))
    if not eligible:
        return None, None, True

    eligible.sort()
    nearest_distance, nearest_site = eligible[0]
    if len(eligible) == 1:
        confidence = (
            1.0
            if any(
                math.hypot(point_x - region.center_x, point_y - region.center_y)
                <= region.radius
                for region in regions
            )
            else 0.0
        )
        return nearest_site, confidence, False
    second_distance = eligible[1][0]
    confidence = (
        (second_distance - nearest_distance) / second_distance
        if second_distance > 0
        else 0.0
    )
    if second_distance <= ratio * nearest_distance:
        return None, confidence, False
    if not any(
        math.hypot(point_x - region.center_x, point_y - region.center_y) <= region.radius
        for region in regions
    ):
        return nearest_site, 0.0, False
    return nearest_site, confidence, False


def _finite_point(x: float, y: float) -> tuple[float, float]:
    try:
        point_x, point_y = float(x), float(y)
    except (TypeError, ValueError) as exc:
        raise ValueError("Game coordinates must be finite numbers") from exc
    if not math.isfinite(point_x) or not math.isfinite(point_y):
        raise ValueError("Game coordinates must be finite numbers")
    return point_x, point_y