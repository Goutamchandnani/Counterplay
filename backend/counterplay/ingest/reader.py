"""Streaming reader for GRID series event feeds."""

from collections.abc import Iterator
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

import zstandard


@dataclass(frozen=True)
class Envelope:
    payload: dict[str, Any]
    session_index: int


def iter_envelopes(path: str | Path) -> Iterator[Envelope]:
    """Yield decoded envelopes from a zstd JSONL feed, with one-based sessions."""
    session_index = 0
    with zstandard.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            payload = json.loads(line)
            events = payload.get("events", [])
            if any(event.get("type") == "grid-started-feed" for event in events):
                session_index += 1
            elif session_index == 0:
                session_index = 1
            yield Envelope(payload=payload, session_index=session_index)