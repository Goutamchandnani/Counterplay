from pathlib import Path

import pytest

from counterplay.api.hf_dataset import REQUIRED_DATA_FILES, upload_processed_data
from counterplay.api.bootstrap_data import bootstrap_data


def _create_processed_files(processed_dir: Path, files=REQUIRED_DATA_FILES):
    for relative_path in files:
        path = processed_dir / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"parquet")


def test_bootstrap_is_noop_when_dataset_repo_is_unset(tmp_path):
    calls = []

    result = bootstrap_data(
        environ={"COUNTERPLAY_DATA_DIR": str(tmp_path / "processed")},
        downloader=lambda **kwargs: calls.append(kwargs),
    )

    assert result == []
    assert calls == []
    assert not (tmp_path / "processed").exists()


def test_bootstrap_skips_download_when_all_required_files_exist(tmp_path):
    _create_processed_files(tmp_path)
    calls = []

    result = bootstrap_data(
        environ={
            "COUNTERPLAY_HF_DATASET_REPO": "owner/private-data",
            "COUNTERPLAY_DATA_DIR": str(tmp_path),
            "HF_TOKEN": "test-read-token",
        },
        downloader=lambda **kwargs: calls.append(kwargs),
    )

    assert result == []
    assert calls == []


def test_bootstrap_downloads_only_missing_required_files_with_env_token(tmp_path):
    existing = REQUIRED_DATA_FILES[0]
    _create_processed_files(tmp_path, [existing])
    calls = []

    def downloader(**kwargs):
        calls.append(kwargs)
        target = tmp_path / kwargs["filename"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"downloaded")
        return str(target)

    missing = bootstrap_data(
        environ={
            "COUNTERPLAY_HF_DATASET_REPO": "owner/private-data",
            "COUNTERPLAY_DATA_DIR": str(tmp_path),
            "HF_TOKEN": "test-read-token",
        },
        downloader=downloader,
    )

    expected_missing = list(REQUIRED_DATA_FILES[1:])
    assert missing == expected_missing
    assert [call["filename"] for call in calls] == expected_missing
    assert all(call["repo_id"] == "owner/private-data" for call in calls)
    assert all(call["repo_type"] == "dataset" for call in calls)
    assert all(call["token"] == "test-read-token" for call in calls)
    assert all(call["local_dir"] == str(tmp_path) for call in calls)


def test_bootstrap_requires_env_token_when_private_data_is_missing(tmp_path):
    calls = []

    with pytest.raises(RuntimeError, match="HF_TOKEN"):
        bootstrap_data(
            environ={
                "COUNTERPLAY_HF_DATASET_REPO": "owner/private-data",
                "COUNTERPLAY_DATA_DIR": str(tmp_path),
            },
            downloader=lambda **kwargs: calls.append(kwargs),
        )

    assert calls == []


class _FakeHfApi:
    def __init__(self, private=True):
        self.private = private
        self.created = []
        self.uploads = []

    def create_repo(self, **kwargs):
        self.created.append(kwargs)

    def repo_info(self, **kwargs):
        return type("RepoInfo", (), {"private": self.private})()

    def upload_folder(self, **kwargs):
        self.uploads.append(kwargs)
        return "commit-sha"


def test_upload_creates_private_dataset_and_only_uploads_required_artifacts(tmp_path):
    _create_processed_files(tmp_path)
    (tmp_path / "debug.log").write_text("not an artifact", encoding="utf-8")
    api = _FakeHfApi()

    result = upload_processed_data(
        repo_id="owner/private-data",
        processed_dir=tmp_path,
        token="test-write-token",
        api=api,
    )

    assert result == "commit-sha"
    assert api.created == [
        {
            "repo_id": "owner/private-data",
            "repo_type": "dataset",
            "private": True,
            "exist_ok": True,
        }
    ]
    assert api.uploads == [
        {
            "folder_path": str(tmp_path),
            "repo_id": "owner/private-data",
            "repo_type": "dataset",
            "allow_patterns": list(REQUIRED_DATA_FILES),
            "token": "test-write-token",
        }
    ]


def test_upload_refuses_an_existing_public_dataset(tmp_path):
    _create_processed_files(tmp_path)
    api = _FakeHfApi(private=False)

    with pytest.raises(ValueError, match="must be private"):
        upload_processed_data(
            repo_id="owner/public-data",
            processed_dir=tmp_path,
            token="test-write-token",
            api=api,
        )

    assert api.created
    assert api.uploads == []


def test_upload_requires_all_runtime_artifacts_before_creating_repo(tmp_path):
    api = _FakeHfApi()

    with pytest.raises(FileNotFoundError, match="models/pre_round_oof.parquet"):
        upload_processed_data(
            repo_id="owner/private-data",
            processed_dir=tmp_path,
            token="test-write-token",
            api=api,
        )

    assert api.created == []
    assert api.uploads == []