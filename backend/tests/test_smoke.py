from pathlib import Path

import counterplay
import counterplay.api
import counterplay.ingest
import counterplay.models
import counterplay.stats
from counterplay.config import data_dir


def test_package_imports():
    assert counterplay.__version__


def test_data_dir_uses_environment_variable(monkeypatch, tmp_path):
    configured_path = tmp_path / "grid-data"
    monkeypatch.setenv("STL_DATA_DIR", str(configured_path))

    assert data_dir() == configured_path


def test_data_dir_defaults_to_starter_repository(monkeypatch):
    monkeypatch.delenv("STL_DATA_DIR", raising=False)

    assert data_dir() == Path(__file__).resolve().parents[3] / "stl-hackathon-2026-grid-starter"