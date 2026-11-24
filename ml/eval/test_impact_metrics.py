import pytest

from ml.eval.impact_metrics import execution_metrics, proposal_metrics, ranking_metrics
from ml.event_impact_v1.test_light_v2 import sample, validate


def test_rank_quality_not_inflated_by_missing_results_or_unjudged_items():
    pool = {"company_a": ["good", "bad"]}
    labels = {"company_a": {"good": 3, "bad": 0}}
    r = ranking_metrics(pool, labels, {"company_a": ["good"]})
    assert r["p_at_k"] == 0.2 and r["ndcg_at_k"] == 1
    missing = ranking_metrics(pool, {"company_a": {"good": 3}}, {"company_a": ["good"]})
    assert missing["p_at_k"] is None and missing["ndcg_at_k"] is None
    empty = ranking_metrics(pool, labels, {})
    assert empty["p_at_k"] == 0 and empty["ndcg_at_k"] == 0


def test_ndcg_uses_common_pool_not_only_returned_results():
    r = ranking_metrics(
        {"c": ["best", "weak"]}, {"c": {"best": 3, "weak": 1}}, {"c": ["weak"]}
    )
    assert 0 < r["ndcg_at_k"] < 0.15
    assert r["ndcg_query_denominator"] == 1
    zero = ranking_metrics({"c": ["bad"]}, {"c": {"bad": 0}}, {"c": ["bad"]})
    assert zero["ndcg_at_k"] is None and zero["queries_without_relevant_items"] == 1


def test_duplicate_or_out_of_pool_results_are_not_hidden():
    with pytest.raises(ValueError, match="duplicate_candidate"):
        ranking_metrics({"c": ["a"]}, {"c": {"a": 1}}, {"c": ["a", "a"]})
    with pytest.raises(ValueError, match="outside_frozen_pool"):
        ranking_metrics({"c": ["a"]}, {"c": {"a": 1}}, {"c": ["invented"]})


def test_validator_acceptance_is_not_semantic_quality():
    event, p = sample()
    light = validate(event, [p])
    metrics = proposal_metrics([light])
    assert metrics["structurally_accepted_proposals"] == 1
    assert metrics["accepted_on_review"]["value"] is None
    assert not metrics["semantic_quality_verified"]
    judgments = [
        {
            "hypothesis_id": light.hypotheses[0].hypothesis_id,
            "verdict": "rejected",
            "errors": ["unsupported_economic_step"],
            "adds_to_baseline": True,
        }
    ]
    reviewed = proposal_metrics([light], judgments)
    assert reviewed["accepted_additions_to_baseline"] == 0
    assert reviewed["reviewed_with_errors"]["value"] == 1


def test_missing_usage_is_unknown_not_zero_cost():
    r = execution_metrics(
        [
            {
                "seconds": 1.0,
                "http_status": 200,
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 4,
                    "total_tokens": 14,
                },
            },
            {"seconds": 3.0, "http_status": None, "usage": None},
        ]
    )
    assert r["attempts"] == 2 and r["usage_unknown_attempts"] == 1
    assert r["reported_total_tokens"] == 14 and r["http_seconds_median"] == 2
    assert r["cost_rub"] is None


def test_repeated_proposals_are_counted_not_crash_or_double_reviewed():
    event, p = sample()
    result = validate(event, [p, p])
    metrics = proposal_metrics([result])
    assert metrics["structurally_accepted_proposals"] == 2
    assert metrics["unique_proposals"] == 1 and metrics["duplicate_proposals"] == 1
    assert metrics["review_coverage"]["denominator"] == 1
