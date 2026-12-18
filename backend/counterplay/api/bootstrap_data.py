"""Optionally fetch missing processed artifacts before the API starts."""

import os
from pathlib import Path
from typing import Any, Mapping

from .hf_dataset import missing_data_files
from .store import PROJECT_ROOT, PROCESSED_DATA_DIR


def bootstrap_data(
    environ: Mapping[str, str] | None = None,
    processed_dir: Path | None = None,
    downloader: Any | None = None,
) -> list[str]:
    """Download missing required files only when a Dataset repo is configured."""
    environment = os.environ if environ is None else environ
    repo_id = environment.get("COUNTERPLAY_HF_DATASET_REPO", "").strip()
    if not repo_id:
        return []

    if processed_dir is None:
        configured_dir = environment.get("COUNTERPLAY_DATA_DIR")
        if configured_dir:
            processed_dir = Path(configured_dir).expanduser()
        else:
            processed_dir = PROCESSED_DATA_DIR

    processed_dir = processed_dir.expanduser()
    if not processed_dir.is_absolute():
        processed_dir = PROJECT_ROOT / processed_dir

    missing = missing_data_files(processed_dir)
    if not missing:
        return []

    token = environment.get("HF_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "HF_TOKEN must be configured to download the private Hugging Face Dataset"
        )

    if downloader is None:
        from huggingface_hub import hf_hub_download

        downloader = hf_hub_download

    for filename in missing:
        destination = processed_dir / filename
        destination.parent.mkdir(parents=True, exist_ok=True)
        downloader(
            repo_id=repo_id,
            filename=filename,
            repo_type="dataset",
            token=token,
            local_dir=str(processed_dir),
        )
        if not destination.is_file():
            raise RuntimeError(
                f"Hugging Face download completed without creating {filename}"
            )

    return missing


def main() -> None:
    downloaded = bootstrap_data()
    if downloaded:
        print(
            "Downloaded required processed artifacts from the configured Hugging Face Dataset: "
            + ", ".join(downloaded)
        )


if __name__ == "__main__":
    main()