import json

import zstandard

from counterplay.ingest.reader import iter_envelopes


def _write_feed(path, envelopes):
    with zstandard.open(path, "wt", encoding="utf-8") as stream:
        for envelope in envelopes:
            stream.write(json.dumps(envelope) + "\n")


def test_iter_envelopes_tracks_grid_feed_sessions(tmp_path):
    feed_path = tmp_path / "events.jsonl.zst"
    _write_feed(
        feed_path,
        [
            {"sequenceNumber": 1, "events": [{"type": "grid-started-feed"}]},
            {"sequenceNumber": 2, "events": [{"type": "game-started-round"}]},
            {"sequenceNumber": 1, "events": [{"type": "grid-started-feed"}]},
            {"sequenceNumber": 2, "events": [{"type": "game-started-round"}]},
        ],
    )

    envelopes = list(iter_envelopes(feed_path))

    assert [envelope.session_index for envelope in envelopes] == [1, 1, 2, 2]
    assert [envelope.payload["sequenceNumber"] for envelope in envelopes] == [1, 2, 1, 2]


def test_iter_envelopes_uses_first_session_when_start_marker_is_missing(tmp_path):
    feed_path = tmp_path / "events.jsonl.zst"
    _write_feed(feed_path, [{"sequenceNumber": 1, "events": []}])

    envelopes = list(iter_envelopes(feed_path))

    assert len(envelopes) == 1
    assert envelopes[0].session_index == 1