import json
import math
from pathlib import Path

import pytest

from counterplay import maps
from counterplay.maps import (
    assign_centroid_site,
    assign_named_site,
    game_to_minimap,
    inside_named_site_region,
    minimap_dimensions,
    minimap_path,
    site_regions,
    supported_maps,
)


MAPS_DIR = Path(__file__).resolve().parents[2] / "data" / "maps"


def _api_maps():
    payload = json.loads((MAPS_DIR / "valorant-api-maps.json").read_text(encoding="utf-8"))
    return {map_data["displayName"].casefold(): map_data for map_data in payload["data"]}


def test_maps_dir_defaults_to_repo_cache_and_supports_absolute_or_relative_override(
    monkeypatch, tmp_path
):
    monkeypatch.delenv("COUNTERPLAY_MAPS_DIR", raising=False)
    assert maps._configured_maps_dir() == maps.PROJECT_ROOT / "data" / "maps"

    monkeypatch.setenv("COUNTERPLAY_MAPS_DIR", str(tmp_path / "map-cache"))
    assert maps._configured_maps_dir() == tmp_path / "map-cache"

    monkeypatch.setenv("COUNTERPLAY_MAPS_DIR", "private/maps")
    assert maps._configured_maps_dir() == maps.PROJECT_ROOT / "private" / "maps"


def test_every_cached_callout_transforms_inside_minimap_bounds():
    api_maps = _api_maps()
    maps = supported_maps()
    assert maps

    for map_name in maps:
        callouts = api_maps[map_name.casefold()]["callouts"]
        assert callouts
        width, height = minimap_dimensions(map_name)
        for callout in callouts:
            location = callout["location"]
            x, y = game_to_minimap(location["x"], location["y"], map_name)
            assert 0 <= x < width, f"{map_name} {callout['regionName']} x={x} outside minimap"
            assert 0 <= y < height, f"{map_name} {callout['regionName']} y={y} outside minimap"


def test_ascent_a_site_transform_reference():
    callout = next(
        callout
        for callout in _api_maps()["ascent"]["callouts"]
        if callout["regionName"] == "Site" and callout["superRegionName"] == "A"
    )
    x, y = game_to_minimap(
        callout["location"]["x"], callout["location"]["y"], "Ascent"
    )

    assert x == pytest.approx(358, abs=10)
    assert y == pytest.approx(146, abs=10)


def test_named_region_centers_assign_to_their_sites():
    for map_name in supported_maps():
        for region in site_regions(map_name):
            site, confidence = assign_named_site(
                region.center_x, region.center_y, map_name
            )
            assert site == region.site
            assert confidence == 1.0 or confidence > 0
            assert inside_named_site_region(region.center_x, region.center_y, map_name)


def test_assignment_keeps_missing_and_ambiguous_positions_null():
    assert assign_named_site(None, None, "Bind") == (None, None)

    first, second = site_regions("Bind")
    midpoint_x = (first.center_x + second.center_x) / 2
    midpoint_y = (first.center_y + second.center_y) / 2
    site, confidence = assign_named_site(midpoint_x, midpoint_y, "Bind")

    assert site is None
    assert confidence == pytest.approx(0.0)


def test_outside_region_nearest_site_is_marked_low_confidence():
    region = next(region for region in site_regions("Bind") if region.site == "B")
    x = region.center_x + region.radius + 1
    y = region.center_y

    assert not inside_named_site_region(x, y, "Bind")
    site, confidence = assign_named_site(x, y, "Bind")

    assert site == "B"
    assert confidence == 0.0


def test_minimap_path_rejects_cached_path_outside_map_directory(monkeypatch, tmp_path):
    monkeypatch.setattr(maps, "MAPS_DIR", tmp_path / "data" / "maps")
    monkeypatch.setattr(
        maps,
        "_map_data",
        lambda _: {
            "displayName": "Ascent",
            "cachedMinimap": "../../outside.png",
        },
    )

    with pytest.raises(ValueError, match="escapes the cache directory"):
        minimap_path("Ascent")


def test_centroid_site_assignment_accepts_region_and_300_unit_margin_only():
    region = next(region for region in site_regions("Ascent") if region.site == "A")
    near_x = region.center_x + region.radius + 250
    far_x = region.center_x + region.radius + 301

    site, confidence, rejected = assign_centroid_site(near_x, region.center_y, "Ascent")
    rejected_site, _, was_rejected = assign_centroid_site(far_x, region.center_y, "Ascent")

    assert site == "A"
    assert confidence == 0.0
    assert not rejected
    assert rejected_site is None
    assert was_rejected


@pytest.mark.parametrize(
    ("x", "y", "map_name"),
    [(math.nan, 0, "Bind"), (0, math.inf, "Bind"), (0, 0, "unknown map")],
)
def test_map_transform_rejects_invalid_coordinates_and_unknown_maps(x, y, map_name):
    with pytest.raises(ValueError):
        game_to_minimap(x, y, map_name)