import json

import httpx
import pytest

from ml.night_event_corpus.event_matching.review import (
    HTTPSGateway,
    ReviewError,
    review_pair,
)


def observation(event_id):
    return {
        "event_id": event_id,
        "version": 1,
        "category": "monetary_policy",
        "subject": "Bank of Russia",
        "modality": "occurred",
        "event_date_text": "2026-03-20",
        "attributes": {"regulator": "bank_of_russia", "new_rate": "16"},
        "sources": [
            {
                "news_version_id": 101 if event_id == "a" else 202,
                "evidence": [
                    {
                        "evidence_id": "quote-" + event_id,
                        "quote": "Bank of Russia raised its key rate to 16%",
                        "field": "body",
                        "start": 10,
                        "end": 52,
                    }
                ],
            }
        ],
    }


def completion(decision, *, evidence=None):
    content = {
        "decision": decision,
        "compatible_fields": ["regulator"],
        "contradictions": [],
        "evidence": evidence or {"left": ["quote-a"], "right": ["quote-b"]},
    }
    return {
        "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(content)}}
        ],
        "usage": {"completion_tokens": 15},
    }


def test_subject_uncertainty_escalates_to_glm_high():
    requests = []

    def call(request):
        requests.append(request)
        return completion("uncertain" if len(requests) == 1 else "same_event")

    verdict = review_pair(observation("a"), observation("b"), call)
    assert verdict["decision"] == "same_event"
    assert verdict["evidence"] == {"left": ["quote-a"], "right": ["quote-b"]}
    assert requests[0]["model"] == "z-ai/glm-5.3-flash"
    assert requests[0]["stage"] == "glm_low"
    assert requests[0]["read_timeout"] == 30
    assert requests[0]["reasoning_effort"] == "low"
    assert requests[1]["model"] == "z-ai/glm-5.3-flash"
    assert requests[1]["reasoning_effort"] == "high"
    assert requests[1]["stage"] == "glm_high"
    assert requests[1]["read_timeout"] == 180
    assert verdict["escalation_reason"] == "glm_low_uncertain"


def test_invalid_quote_reference_does_not_escalate():
    requests = []

    def call(request):
        requests.append(request)
        return completion(
            "same_event", evidence={"left": ["quote-b"], "right": ["quote-b"]}
        )

    verdict = review_pair(observation("a"), observation("b"), call)
    assert verdict["decision"] == "uncertain"
    assert verdict["technical_error"] == "invalid_evidence_reference"
    assert len(requests) == 1


def test_transport_error_does_not_escalate():
    requests = []

    def call(request):
        requests.append(request)
        raise ReviewError("read_timeout")

    verdict = review_pair(observation("a"), observation("b"), call)
    assert verdict["technical_error"] == "read_timeout"
    assert len(requests) == 1


def test_missing_evidence_has_no_model_call():
    left = observation("a")
    left["sources"] = []
    verdict = review_pair(
        left, observation("b"), lambda _: pytest.fail("unexpected call")
    )
    assert verdict["decision"] == "uncertain"
    assert verdict["reason"] == "missing_evidence"


def test_contradictory_normalized_numbers_cannot_merge():
    right = observation("b")
    right["attributes"]["new_rate"] = "16.5"
    verdict = review_pair(observation("a"), right, lambda _: completion("same_event"))
    assert verdict["decision"] == "possible_correction"


@pytest.mark.parametrize(
    ("escalate_reason", "effort", "max_tokens"),
    [(None, "low", 1024), ("multiple_candidates", "high", 8192)],
)
def test_gateway_sends_only_supported_parameters_to_approved_url(
    escalate_reason, effort, max_tokens
):
    def handle(request):
        assert request.url.path == "/v1/chat/completions"
        body = json.loads(request.content)
        assert "connect_timeout" not in body
        assert body["reasoning_effort"] == effort
        assert body["max_tokens"] == max_tokens
        return httpx.Response(200, json=completion("same_event"))

    with HTTPSGateway(
        "https://test.invalid/v1", "fixture-key", transport=httpx.MockTransport(handle)
    ) as gateway:
        verdict = review_pair(
            observation("a"),
            observation("b"),
            gateway,
            escalate_reason=escalate_reason,
        )
    assert verdict["decision"] == "same_event"
    assert len(verdict["attempts"]) == 1
