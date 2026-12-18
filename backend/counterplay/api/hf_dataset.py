"""Private Hugging Face Dataset artifact contract and uploader."""

from pathlib import Path
from typing import Any

from .store import OOF_FILES, TABLE_FILES


REQUIRED_DATA_FILES = tuple(TABLE_FILES.values()) + tuple(
    f"models/{filename}" for filename in OOF_FILES.values()
)


def missing_data_files(processed_dir: Path) -> list[str]:
    return [
        filename
        for filename in REQUIRED_DATA_FILES
        if not (processed_dir / filename).is_file()
    ]


def upload_processed_data(
    repo_id: str,
    processed_dir: Path,
    token: str | None = None,
    api: Any | None = None,
) -> Any:
    """Upload only API-required Parquets after verifying Dataset privacy."""
    if not repo_id.strip():
        raise ValueError("A Hugging Face Dataset repo id is required")

    processed_dir = processed_dir.expanduser().resolve()
    missing = missing_data_files(processed_dir)
    if missing:
        raise FileNotFoundError(
            "Missing required processed files: " + ", ".join(missing)
        )

    for filename in REQUIRED_DATA_FILES:
        artifact = processed_dir / filename
        if not artifact.resolve().is_relative_to(processed_dir):
            raise ValueError(f"Processed artifact escapes data directory: {filename}")

    if api is None:
        from huggingface_hub import HfApi

        api = HfApi(token=token)

    api.create_repo(
        repo_id=repo_id,
        repo_type="dataset",
        private=True,
        exist_ok=True,
    )
    repo_info = api.repo_info(repo_id=repo_id, repo_type="dataset")
    if getattr(repo_info, "private", False) is not True:
        raise ValueError(
            f"Hugging Face Dataset {repo_id!r} must be private; refusing upload"
        )

    return api.upload_folder(
        folder_path=str(processed_dir),
        repo_id=repo_id,
        repo_type="dataset",
        allow_patterns=list(REQUIRED_DATA_FILES),
        token=token,
    )