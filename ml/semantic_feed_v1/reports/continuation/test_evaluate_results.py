from copy import deepcopy

from ml.semantic_feed_v1.reports.continuation.evaluate_results import (
    summarize,
    summarize_attempts,
)
from ml.semantic_feed_v1.semantic import fingerprint


def test_pairing_requires_identical_settings_other_than_reasoning():
    context = {
        "event_id": "e",
        "company_id": "U_27148",
        "pair_id": "U_27148:e",
        "event_type": "other",
    }
    low = {
        "identity": {
            "context": context,
            "request": {"reasoning_effort": "low", "temperature": 0},
        },
        "raw_response": "",
        "raw_fingerprint": fingerprint(""),
        "result": None,
    }
    high = deepcopy(low)
    high["identity"]["request"]["reasoning_effort"] = "high"
    labels = [
        {
            "event_id": "e",
            "company_id": "U_27148",
            "case_id": "P1",
            "decision": "no_match",
        }
    ]
    result = summarize([low, high], labels)
    assert result["matched_low_high_count"] == 1
    assert result["reasoning_modes"]["high"]["diagnostic_comparison"]["counts"] == {
        "unassessed": 1
    }
    high["identity"]["request"]["temperature"] = 1
    assert summarize([low, high], labels)["matched_low_high_count"] == 0


def test_rejects_raw_tampering():
    try:
        summarize(
            [
                {
                    "identity": {"context": {}},
                    "raw_response": "changed",
                    "raw_fingerprint": fingerprint(""),
                }
            ],
            [],
        )
    except ValueError as exc:
        assert str(exc) == "raw fingerprint mismatch"
    else:
        raise AssertionError("tampered raw accepted")


def test_attempts_separate_reported_cost_from_shared_delta_and_missing_usage():
    before = {
        "timestamp": "2026-10-24T00:00:00Z",
        "spend": 10,
        "budget_reset_at": "same",
    }
    after = {**before, "timestamp": "2026-10-24T00:00:01Z", "spend": 10}
    record = {
        "attempt_id": 1,
        "request": {"reasoning_effort": "high"},
        "status": "ok",
        "finish_reason": "stop",
        "usage": {
            "total_tokens": 100,
            "cost": 0.2,
            "completion_tokens_details": {"reasoning_tokens": 20},
        },
        "gateway_budget_before": before,
        "gateway_budget_after": after,
        "raw_api_response": {"choices": []},
    }
    result = summarize_attempts(
        [record, deepcopy(record)], [{"attempt_id": 1}, {"attempt_id": 2}]
    )
    assert result["result_records"] == 1
    assert result["reserved_attempt_ids_without_result"] == [2]
    assert result["reasoning_modes"]["high"]["reported_totals"]["cost"] == 0.2
    assert (
        result["reasoning_modes"]["high"]["reported_totals"]["reasoning_tokens"] == 20
    )
    assert (
        result["reasoning_modes"]["high"]["missing_telemetry_counts"]["latency_seconds"]
        == 1
    )
    assert (
        result["shared_gateway_budget_observations"]["observed_shared_spend_delta"] == 0
    )
