"""Render local, GRID-derived site-region and plant-position overlays."""

import argparse
from pathlib import Path
import re

import polars as pl
from PIL import Image, ImageDraw, ImageFont

from counterplay.maps import (
    game_to_minimap,
    minimap_path,
    site_regions,
    supported_maps,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "docs" / "debug"
SITE_COLORS = {
    "A": (0, 205, 255),
    "B": (255, 95, 85),
    "C": (185, 125, 255),
}


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def _region_bounds(region, map_name: str) -> tuple[float, float, float, float]:
    horizontal = [
        game_to_minimap(region.center_x, region.center_y + offset, map_name)[0]
        for offset in (-region.radius, region.radius)
    ]
    vertical = [
        game_to_minimap(region.center_x + offset, region.center_y, map_name)[1]
        for offset in (-region.radius, region.radius)
    ]
    return min(horizontal), min(vertical), max(horizontal), max(vertical)


def render_debug_maps(
    processed_dir: Path = DEFAULT_PROCESSED_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, int]:
    games_path = processed_dir / "games.parquet"
    rounds_path = processed_dir / "rounds.parquet"
    if not games_path.is_file() or not rounds_path.is_file():
        raise FileNotFoundError(
            f"Run the full ingest first; expected {games_path} and {rounds_path}"
        )

    games = pl.read_parquet(games_path).select("game_id", "session", "map")
    plants = (
        pl.read_parquet(rounds_path)
        .filter(
            pl.col("planted").fill_null(False)
            & pl.col("plant_x").is_not_null()
            & pl.col("plant_y").is_not_null()
        )
        .select("game_id", "session", "plant_x", "plant_y")
        .join(games, on=("game_id", "session"), how="inner")
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    counts = {}

    for map_name in supported_maps():
        map_plants = plants.filter(pl.col("map").str.to_lowercase() == map_name.casefold())
        points = map_plants.select("plant_x", "plant_y").to_dicts()
        image = Image.open(minimap_path(map_name)).convert("RGBA")
        overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)

        for region in site_regions(map_name):
            color = SITE_COLORS.get(region.site, (255, 210, 80))
            bounds = _region_bounds(region, map_name)
            draw.ellipse(
                bounds,
                fill=(*color, 36),
                outline=(*color, 240),
                width=3,
            )
            center = game_to_minimap(region.center_x, region.center_y, map_name)
            label_font = ImageFont.load_default()
            draw.text(
                center,
                region.site,
                fill=(255, 255, 255, 255),
                font=label_font,
                stroke_width=2,
                stroke_fill=(0, 0, 0, 255),
            )

        visible_points = 0
        for row in points:
            x, y = game_to_minimap(row["plant_x"], row["plant_y"], map_name)
            if 0 <= x < image.width and 0 <= y < image.height:
                draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=(255, 235, 70, 220))
                visible_points += 1

        image = Image.alpha_composite(image, overlay)
        draw = ImageDraw.Draw(image)
        caption = f"{map_name}: {visible_points} transformed plants"
        draw.rectangle((8, 8, 290, 28), fill=(0, 0, 0, 190))
        draw.text((14, 12), caption, fill=(255, 255, 255, 255), font=ImageFont.load_default())
        path = output_dir / f"{_slug(map_name)}.png"
        image.save(path, format="PNG")
        counts[map_name] = visible_points
        print(f"{map_name}: {visible_points}/{len(points)} positions plotted -> {path}")

    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--processed-dir", type=Path, default=DEFAULT_PROCESSED_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    render_debug_maps(args.processed_dir, args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())