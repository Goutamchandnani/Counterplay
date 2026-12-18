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


def test_scientific_notation_claims_are_extracted_and_verified():
    claims = "The values were 1e6, 2.5e-3, and -3.2E+4."

    assert unverified_numeric_claims(claims, {}) == ["1e6", "2.5e-3", "-3.2E+4"]
    assert not verify_numeric_claims(claims, {})


def test_leading_and_trailing_dot_numeric_claims_are_extracted_as_full_tokens():
    claims = ".5, .5e3, and 1.e3."

    assert unverified_numeric_claims(claims, {}) == [".5", ".5e3", "1.e3"]
    assert verify_numeric_claims(
        claims, {"fraction": 0.5, "scaled": 500, "count": 1000}
    )


def test_identifier_values_are_not_numeric_evidence():
    claim = "The team won 2843069 rounds."

    assert not verify_numeric_claims(claim, {"series_id": "2843069"})
    assert not verify_numeric_claims(claim, {"id": 2843069, "team_id": 2843069})
    assert not verify_numeric_claims(
        "The event happened in 2026.", {"started_at": "2026-12-18T19:31:00Z"}
    )


def test_integer_display_uses_half_unit_rounding_tolerance():
    assert verify_numeric_claims("The score was 7.", {"score": 6.7})
    assert not verify_numeric_claims("The score was 9.", {"score": 6.7})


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


def test_default_provider_timeout_is_four_seconds():
    assert notes._timeout_from_env({}) == 4.0
    assert notes._timeout_from_env({"COUNTERPLAY_LLM_TIMEOUT_SECONDS": "30"}) == 4.0


def test_live_prompt_prohibits_raw_identifiers(monkeypatch):
    monkeypatch.setenv("COUNTERPLAY_LLM_API_KEY", "test-key")
    requests = []

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "The rate was 60.8%."}}]}

    def post(url, **kwargs):
        requests.append(kwargs["json"])
        return Response()

    monkeypatch.setattr(notes.httpx, "post", post)

    assert generate_optional_notes(STATS) == "The rate was 60.8%."
    system_prompt = requests[0]["messages"][0]["content"]
    assert "Do not cite raw internal IDs, UUIDs, timestamps" in system_prompt