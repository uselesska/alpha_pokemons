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


@pytest.mark.parametrize(
    ("column", "decision", "level"),
    [
        ("MAINOKVED_NAME", "direct", "medium"),
        ("MAINOKVED_NAME", "supported_conditional", "medium"),
        ("CL_PRODUCT_LOA_MARK", "direct", "low"),
        ("CL_PRODUCT_LOA_MARK", "supported_conditional", "low"),
        ("REGION", "direct", "unknown"),
    ],
)
def test_impact_from_cited_consequence(column, decision, level):
    from ml.mvp_integration.impact import stored_estimate

    candidate = example()
    payload = candidate["ml_payload"]
    analysis = payload["business_analysis"]
    analysis["context"]["company_features"][0]["source"] = {"column": column}
    analysis["context"]["facts"] = [{"id": "f", "text": "A fact."}]
    analysis["draft"]["risks"] = [
        {"text": "Possible effect", "feature_ids": ["p"], "evidence_ids": ["f"]}
    ]
    payload["semantic"]["result"]["decision"] = decision
    ratings = ratings_for(candidate)
    assert ratings["impact"]["level"] == level

    card = {
        "impact": {"level": "unknown"},
        "relevance": {
            "assessment": {"decision": decision, "impact_status": "not_assessed"},
            "matched_features": [{"ref": column}],
        },
        "sources": [
            {"id": "p", "type": "profile", "title": column},
            {"id": "n", "type": "news"},
        ],
        "risks": [
            {
                "text": "Possible effect",
                "citations": [{"source_id": "n", "quote": "A fact."}],
                "source_ids": ["n", "p"],
                "feature_refs": [column],
            }
        ],
        "opportunities": [],
    }
    legacy = stored_estimate(card)
    if level == "unknown":
        assert legacy is None
    else:
        assert legacy == {k: ratings["impact"][k] for k in ("level", "score", "basis")}
    card["risks"][0]["source_ids"] = ["n"]
    assert stored_estimate(card) is None
    analysis["draft"]["risks"][0]["evidence_ids"] = ["p"]
    assert ratings_for(candidate)["impact"]["level"] == "unknown"


@pytest.mark.parametrize(
    ("side", "claim", "quote", "expected"),
    [
        (
            "risks",
            "При запрете возможен срыв поставок.",
            "Установлен запрет на вывоз.",
            "high",
        ),
        (
            "risks",
            "При запрете возможен срыв поставок.",
            "Изменился объём торгов.",
            "medium",
        ),
        (
            "risks",
            "Это не приведёт к срыву поставок.",
            "Установлен запрет на вывоз.",
            "medium",
        ),
        ("risks", "Есть риск срыва поставок.", "Отменён запрет на вывоз.", "medium"),
        (
            "risks",
            "Увеличатся затраты на документацию.",
            "Меняется форма отчётности.",
            "medium",
        ),
        (
            "risks",
            "Потребуется обновить документацию.",
            "Меняется форма отчётности.",
            "low",
        ),
        (
            "opportunities",
            "Компания сможет возобновить поставки.",
            "Снят запрет на ввоз.",
            "high",
        ),
    ],
)
def test_severity_is_independent_of_connection_type(side, claim, quote, expected):
    from ml.mvp_integration.impact import estimate

    for decision in ("direct", "supported_conditional"):
        result = estimate(decision, [(side, claim, {"MAINOKVED_CODE"}, [quote])])
        assert result["level"] == expected
