"""Critical rubric invariants, not a claim of statistically measured accuracy."""

from copy import deepcopy

import pytest
from pydantic import ValidationError
from radar_ai.schemas.insight import Relevance

from ml.mvp_integration.scoring import ratings_for


def example():
    return {
        "facts": [{"quote": "source fact"}],
        "ml_payload": {
            "semantic": {
                "result": {
                    "decision": "supported_conditional",
                    "company_feature_refs": ["p"],
                    "event_evidence_refs": ["f"],
                    "unsupported_premises": [],
                    "missing_evidence": ["amount unknown"],
                }
            },
            "event": {"assertion_status": "occurred"},
            "business_analysis": {
                "context": {"company_features": [{"id": "p"}]},
                "draft": {
                    "personalized_conclusions": [{"feature_ids": ["p"]}],
                    "actions": [],
                    "risks": [{}],
                    "opportunities": [],
                },
            },
        },
    }


def test_conditional_score_cannot_be_inflated_with_repeated_sources():
    candidate = example()
    first = ratings_for(candidate)
    repeated = deepcopy(candidate)
    repeated["facts"] *= 50
    repeated["ml_payload"]["business_analysis"]["context"]["company_features"] *= 50
    assert ratings_for(repeated) == first
    assert first["relevance_score"] == 0.8
    assert first["impact"]["level"] == "unknown"
    assert first["confidence"] == "medium"


def test_unsupported_company_exposure_cannot_receive_a_score():
    candidate = example()
    candidate["ml_payload"]["semantic"]["result"]["company_feature_refs"] = ["unknown"]
    with pytest.raises(ValueError, match="observed_company_evidence"):
        ratings_for(candidate)


def test_card_schema_binds_score_to_rubric_and_accepts_legacy_cards():
    ratings = ratings_for(example())
    body = {
        "score": 0.8,
        "matched_features": [],
        "explanation": "Explanation",
        "assessment": ratings["assessment"],
    }
    assert Relevance.model_validate(body).score == 0.8
    with pytest.raises(ValidationError):
        Relevance.model_validate(dict(body, score=0.99))
    legacy = Relevance.model_validate(
        {"score": 0, "matched_features": [], "explanation": None}
    )
    assert "assessment" not in legacy.model_dump(mode="json")
