import httpx

from counterplay.api import notes
from counterplay.api.notes import (
    generate_optional_notes,
    unverified_numeric_claims,
    verify_numeric_claims,
)


STATS = {
    "win_rate": 0.6078,
    "wins": 6,
    "n": 10,
    "unsupported_context": 42,
}


class SequenceDraftClient:
    def __init__(self, drafts):
        self.drafts = list(drafts)
        self.feedback = []

    def draft(self, stats_json, feedback):
        self.feedback.append(feedback)
        return self.drafts.pop(0)


def test_numeric_verifier_accepts_ratio_and_percentage_rounding_equivalence():
    assert verify_numeric_claims("The rate was 0.6078.", STATS)
    assert verify_numeric_claims("The rate was 60.8%.", STATS)
    assert verify_numeric_claims("The rate was 61%.", STATS)
    assert verify_numeric_claims("The rate was sixty-one percent.", STATS)
    assert verify_numeric_claims("Control the first-kill pattern.", STATS)
    assert not verify_numeric_claims("The rate was 62%.", STATS)
    assert not verify_numeric_claims("The rate was seventy percent.", STATS)
    assert unverified_numeric_claims("The rate was 99.9%.", STATS) == ["99.9%"]


def test_valid_grounded_draft_passes_through_intact(monkeypatch):
    monkeypatch.setenv("COUNTERPLAY_LLM_API_KEY", "test-key")
    draft = "Cloud9 won 6 of 10 rounds. The opponent win rate was 60.8%."
    client = SequenceDraftClient([draft])

    result = generate_optional_notes(STATS, client=client)

    assert result == draft
    assert client.feedback == [None]


def test_fabricated_number_is_retried_and_removed_from_final_draft(monkeypatch):
    monkeypatch.setenv("COUNTERPLAY_LLM_API_KEY", "test-key")
    client = SequenceDraftClient(
        [
            "The win rate was 99.9%.",
            "The win rate was 99.9%. Cloud9 won 6 rounds.",
            "Cloud9 won 6 rounds. The win rate was 99.9%.",
        ]
    )

    result = generate_optional_notes(STATS, client=client)

    assert result == "Cloud9 won 6 rounds."
    assert len(client.feedback) == 3
    assert client.feedback[0] is None
    assert "99.9%" in client.feedback[1]
    assert "99.9%" in client.feedback[2]


def test_no_key_omits_notes_without_calling_injected_client(monkeypatch):
    monkeypatch.delenv("COUNTERPLAY_LLM_API_KEY", raising=False)
    client = SequenceDraftClient(["A note."])

    assert generate_optional_notes(STATS, client=client) is None
    assert client.feedback == []


def test_provider_timeout_is_bounded_and_degrades_to_omitted_notes(monkeypatch):
    monkeypatch.setenv("COUNTERPLAY_LLM_API_KEY", "test-key")
    calls = []

    def timeout_post(url, **kwargs):
        calls.append((url, kwargs))
        raise httpx.TimeoutException("provider timed out")

    monkeypatch.setattr(notes.httpx, "post", timeout_post)

    result = generate_optional_notes(
        STATS,
        environ={
            "COUNTERPLAY_LLM_API_KEY": "test-key",
            "COUNTERPLAY_LLM_TIMEOUT_SECONDS": "30",
        },
    )

    assert result is None
    assert len(calls) == 1
    assert calls[0][1]["timeout"] == notes.MAX_TIMEOUT_SECONDS