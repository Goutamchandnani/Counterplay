from pathlib import Path


def test_required_data_and_secret_patterns_are_ignored():
    repository_root = Path(__file__).resolve().parents[2]
    patterns = set((repository_root / ".gitignore").read_text().splitlines())

    assert {
        "*.zst",
        "*.jsonl",
        "*.parquet",
        "*.duckdb",
        "data/processed/",
        ".env",
        "node_modules/",
        ".venv/",
        "stl-hackathon-2026-grid-starter/",
    } <= patterns