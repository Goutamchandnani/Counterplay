"""Explicitly fetch and cache public Valorant map metadata and minimaps."""

import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlparse

import httpx


MAPS_URL = "https://valorant-api.com/v1/maps"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MAPS_DIR = PROJECT_ROOT / "data" / "maps"


def _slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _image_suffix(url: str) -> str:
    suffix = Path(urlparse(url).path).suffix.lower()
    return suffix if suffix in {".png", ".jpg", ".jpeg", ".webp"} else ".png"


def fetch_maps(output_dir: Path = MAPS_DIR) -> None:
    minimap_dir = output_dir / "minimaps"
    minimap_dir.mkdir(parents=True, exist_ok=True)

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        response = client.get(MAPS_URL)
        response.raise_for_status()
        try:
            payload = response.json()
        except ValueError as exc:
            raise ValueError("Valorant API returned invalid JSON") from exc

        maps = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(maps, list) or not maps:
            raise ValueError("Valorant API response has no non-empty data array")

        for map_data in maps:
            if not isinstance(map_data, dict) or not map_data.get("displayName"):
                raise ValueError("Valorant API response contains an invalid map entry")
            transform_fields = (
                "xMultiplier",
                "yMultiplier",
                "xScalarToAdd",
                "yScalarToAdd",
            )
            if any(map_data.get(field) is None for field in transform_fields):
                continue
            image_url = map_data.get("displayIcon")
            if not isinstance(image_url, str) or not image_url.startswith("https://"):
                continue
            image_name = f"{_slug(map_data['displayName'])}{_image_suffix(image_url)}"
            image_response = client.get(image_url)
            image_response.raise_for_status()
            if not image_response.content:
                raise ValueError(f"Empty minimap image for {map_data['displayName']}")
            (minimap_dir / image_name).write_bytes(image_response.content)
            map_data["cachedMinimap"] = f"minimaps/{image_name}"

    (output_dir / "valorant-api-maps.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=MAPS_DIR,
        help="cache directory (default: data/maps)",
    )
    args = parser.parse_args()
    try:
        fetch_maps(args.output_dir)
    except (httpx.HTTPError, OSError, ValueError) as exc:
        print(f"Map cache fetch failed: {exc}", file=sys.stderr)
        return 1
    print(f"Cached Valorant map metadata and minimaps in {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())