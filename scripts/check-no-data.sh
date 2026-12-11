#!/bin/sh
set -eu

data_pattern='\.(zst|jsonl|parquet|duckdb)$'
tracked_files=$(git ls-files | grep -Ei "$data_pattern" || true)
staged_files=$(git diff --cached --name-only --diff-filter=ACMR | grep -Ei "$data_pattern" || true)

if [ -n "$tracked_files" ]; then
    printf 'Forbidden tracked data files found:\n%s\n' "$tracked_files" >&2
    exit 1
fi

if [ -n "$staged_files" ]; then
    printf 'Forbidden staged data files found:\n%s\n' "$staged_files" >&2
    exit 1
fi