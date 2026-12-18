#!/bin/sh
set -eu

if [ "$(id -u)" -eq 0 ]; then
    data_dir="${COUNTERPLAY_DATA_DIR:-/app/data/processed}"
    mkdir -p "$data_dir"
    chown counterplay:counterplay "$data_dir"
    exec gosu counterplay "$0" "$@"
fi

python -m counterplay.api.bootstrap_data
exec uvicorn counterplay.api.app:app --host 0.0.0.0 --port "${PORT:-8000}"