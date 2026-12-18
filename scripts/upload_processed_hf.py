#!/usr/bin/env python3
"""Upload the API's processed Parquet artifacts to a private HF Dataset."""

import argparse
import os
from pathlib import Path

from counterplay.api.hf_dataset import upload_processed_data
from counterplay.api.store import PROJECT_ROOT, configured_data_dir


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Upload required Counterplay Parquets to a private HF Dataset"
    )
    parser.add_argument(
        "--repo",
        default=os.environ.get("COUNTERPLAY_HF_DATASET_REPO"),
        help="Dataset repo id (defaults to COUNTERPLAY_HF_DATASET_REPO)",
    )
    parser.add_argument(
        "--data-dir",
        default=None,
        help="Processed data directory (defaults to COUNTERPLAY_DATA_DIR or data/processed)",
    )
    args = parser.parse_args()
    if not args.repo:
        parser.error("set --repo or COUNTERPLAY_HF_DATASET_REPO")

    processed_dir = configured_data_dir() if args.data_dir is None else Path(
        args.data_dir
    ).expanduser()
    if not processed_dir.is_absolute():
        processed_dir = PROJECT_ROOT / processed_dir

    result = upload_processed_data(
        repo_id=args.repo,
        processed_dir=processed_dir,
        token=os.environ.get("HF_TOKEN") or None,
    )
    commit_url = getattr(result, "commit_url", None)
    print(f"Uploaded required Parquet artifacts to private Dataset {args.repo}.")
    if commit_url:
        print(commit_url)


if __name__ == "__main__":
    main()