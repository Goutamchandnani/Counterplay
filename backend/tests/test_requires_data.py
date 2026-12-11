import conftest


class _CollectionItem:
    def __init__(self, requires_data):
        self.requires_data = requires_data
        self.added_markers = []

    def get_closest_marker(self, name):
        return object() if name == "requires_data" and self.requires_data else None

    def add_marker(self, marker):
        self.added_markers.append(marker)


def test_requires_data_items_are_skipped_when_processed_data_is_missing(
    monkeypatch, tmp_path
):
    processed_dir = tmp_path / "processed"
    monkeypatch.setattr(conftest, "PROCESSED_DATA_DIR", processed_dir, raising=False)
    requires_data = _CollectionItem(requires_data=True)
    independent = _CollectionItem(requires_data=False)

    conftest.pytest_collection_modifyitems([requires_data, independent])

    assert len(requires_data.added_markers) == 1
    skip_marker = requires_data.added_markers[0]
    assert skip_marker.name == "skip"
    assert skip_marker.kwargs["reason"].startswith("run ingest first")
    assert independent.added_markers == []


def test_requires_data_items_run_when_processed_data_exists(monkeypatch, tmp_path):
    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()
    for table_name in conftest.TABLE_NAMES:
        (processed_dir / f"{table_name}.parquet").touch()
    monkeypatch.setattr(conftest, "PROCESSED_DATA_DIR", processed_dir, raising=False)
    requires_data = _CollectionItem(requires_data=True)

    conftest.pytest_collection_modifyitems([requires_data])

    assert requires_data.added_markers == []