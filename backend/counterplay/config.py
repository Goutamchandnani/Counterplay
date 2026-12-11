"""Runtime configuration for Counterplay."""

import os
from pathlib import Path


def data_dir() -> Path:
    """Return the GRID starter data directory."""
    configured_path = os.environ.get("STL_DATA_DIR")
    if configured_path:
        return Path(configured_path)
    return Path(__file__).resolve().parents[2].parent / "stl-hackathon-2026-grid-starter"