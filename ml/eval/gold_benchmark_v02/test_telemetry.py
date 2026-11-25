from copy import deepcopy

import pytest
from pydantic import ValidationError

from ml.eval.gold_benchmark_v02.telemetry import (
    Telemetry,
    discovery_metrics,
    semantic_metrics,
)


def test_separate_recorded_attempts_verdicts_jobs_and_deduplicated_cards():
    job = {"job_id": "job1", "input_id": "role1", "state": "succeeded"}
    card = {
        "card_id": "card1",
        "job_id": "job1",
        "story_id": "story1",
        "company_id": "company1",
        "role": "risk",
        "channel": "funding",
        "material_revision": "revision1",
        "state": "published",
    }
    ledger = Telemetry.model_validate(
        {
            "stages": [
                {
                    "stage_id": "s1",
                    "input_id": "pair1",
                    "stage": "semantic",
                    "state": "completed",
                    "semantic_verdict": "abstained",
                },
                {
                    "stage_id": "s2",
                    "input_id": "pair2",
                    "stage": "semantic",
                    "state": "not_started",
                    "reason": "discovery_not_selected",
                },
                {
                    "stage_id": "s3",
                    "input_id": "pair3",
                    "stage": "semantic",
                    "state": "failed",
                    "reason": "submission_unknown",
                },
            ],
            "attempts": [
                {
                    "attempt_id": "a1",
                    "stage_id": "s1",
                    "dispatch": "sent",
                    "http_outcome": "ok",
                    "schema_result": "invalid",
                    "latency_ms": 10.0,
                },
                {
                    "attempt_id": "a2",
                    "stage_id": "s1",
                    "dispatch": "sent",
                    "http_outcome": "ok",
                    "schema_result": "valid",
                    "tokens": 7,
                },
                {
                    "attempt_id": "a3",
                    "stage_id": "s1",
                    "dispatch": "sent",
                    "http_outcome": "http_error",
                },
                {
                    "attempt_id": "a4",
                    "stage_id": "s3",
                    "dispatch": "unknown",
                    "http_outcome": "unknown",
                },
            ],
            "jobs": [
                job,
                {
                    "job_id": "job2",
                    "input_id": "role2",
                    "state": "not_started",
                    "reason": "deadline",
                },
            ],
            "cards": [card, {**card, "card_id": "card2"}],
        }
    )
    summary = ledger.summary()
    assert summary["planned_stages"] == 3
    assert summary["semantic_terminal_verdicts"]["value"] == pytest.approx(1 / 3)
    assert summary["semantic_verdict_counts"]["abstained"] == 1
    assert summary["stage_states"]["not_started"] == 1
    assert summary["physical_attempts_confirmed"] == 3
    assert summary["dispatch_unknown"] == 1
    assert summary["http_outcomes_confirmed_attempts"]["http_error"] == 1
    assert summary["gateway_ok"]["value"] == pytest.approx(2 / 3)
    assert summary["schema_valid_on_confirmed_attempts"]["value"] == pytest.approx(
        1 / 3
    )
    assert summary["schema_valid_among_checked"]["value"] == 0.5
    assert summary["latency_ms_confirmed_attempts"] == {
        "known_total": 10.0,
        "observed": 1,
        "missing": 2,
    }
    assert summary["tokens_confirmed_attempts"]["known_total"] == 7
    assert summary["successful_jobs"]["value"] == 0.5
    assert summary["published_cards"] == 2
    assert summary["unique_published_opportunities"] == 1
    assert Telemetry.model_validate(ledger.model_dump(mode="json")) == ledger


def test_empty_denominators_are_null_and_inconsistent_rows_are_rejected():
    empty = {"stages": [], "attempts": [], "jobs": [], "cards": []}
    summary = Telemetry.model_validate(empty).summary()
    assert summary["gateway_ok"] == {"numerator": 0, "denominator": 0, "value": None}
    assert summary["tokens_confirmed_attempts"]["known_total"] is None
    assert summary["semantic_terminal_verdicts"]["value"] is None
    assert discovery_metrics({}, {})["high"]["precision"]["value"] is None
    assert semantic_metrics({}, {})["operational_recall"]["value"] is None
    base = {
        **empty,
        "stages": [
            {
                "stage_id": "s1",
                "input_id": "pair",
                "stage": "semantic",
                "state": "not_started",
                "reason": "deadline",
            }
        ],
    }
    sent = {
        "attempt_id": "a1",
        "stage_id": "s1",
        "dispatch": "sent",
        "http_outcome": "ok",
    }
    with pytest.raises(ValidationError, match="compatible planned stage"):
        Telemetry.model_validate({**base, "attempts": [sent]})
    with pytest.raises(ValidationError, match="schema result requires"):
        Telemetry.model_validate(
            {
                **base,
                "attempts": [
                    {**sent, "http_outcome": "invalid", "schema_result": "valid"}
                ],
            }
        )
    duplicate = deepcopy(base)
    duplicate["stages"].append(duplicate["stages"][0])
    with pytest.raises(ValidationError, match="duplicate stage_id"):
        Telemetry.model_validate(duplicate)


def test_discovery_and_semantic_use_independent_gold_and_denominators():
    discovery = discovery_metrics(
        {"a": "yes", "b": "yes", "c": "no", "d": "unknown", "e": "yes"},
        {"a": "high", "b": "review", "c": "reserve", "d": "high"},
    )
    assert discovery["high"]["precision"]["value"] == 1
    assert discovery["high"]["recall"]["value"] == pytest.approx(1 / 3)
    assert discovery["high"]["selected_unknown"] == 1
    assert discovery["high_review"]["recall"]["value"] == pytest.approx(2 / 3)
    assert discovery["missing_predictions"]["numerator"] == 1

    semantic = semantic_metrics(
        {"a": 0, "b": 2, "c": 3, "d": 3, "e": "unknown"},
        {"a": "positive", "b": "positive", "c": "abstained", "e": "positive"},
    )
    assert semantic["precision"]["value"] == 0.5
    assert semantic["recall_on_classified"]["value"] == 1
    assert semantic["operational_recall"]["value"] == pytest.approx(1 / 3)
    assert semantic["abstentions"]["numerator"] == 1
    assert semantic["missing_terminal_verdicts"]["numerator"] == 1
    assert semantic["positive_on_unknown_labels"] == 1
    with pytest.raises(ValueError, match="invalid Semantic grade"):
        semantic_metrics({"a": 3.0}, {})
