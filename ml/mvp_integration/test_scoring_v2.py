"""evidence-relevance/2: the score follows the channel, not the decision label."""

from copy import deepcopy

import pytest
from radar_ai.schemas.insight import Relevance

from ml.mvp_integration.scoring import ratings_for
from ml.mvp_integration.test_scoring import example


def channel(kind, refs, **extra):
    return {"kind": kind, "feature_refs": refs, "event_fact_ids": ["f"], **extra}


def candidate(channels, used, *, audiences, modality="occurred"):
    data = example()
    payload = data["ml_payload"]
    payload["semantic"]["result"]["company_feature_refs"] = [used]
    payload["business_analysis"]["context"]["company_features"] = [
        {"id": ref} for ch in channels for ref in ch["feature_refs"]
    ]
    payload["business_analysis"]["draft"]["personalized_conclusions"] = [
        {"feature_ids": [used]}
    ]
    payload["event"]["assertion_status"] = modality
    payload["discovery"] = {
        "version": "event-discovery/4",
        "channels": channels,
        "audiences": audiences,
        "portfolio": 115,
    }
    return data


def score(data):
    ratings = ratings_for(data)
    Relevance.model_validate(
        {
            "score": ratings["relevance_score"],
            "matched_features": [],
            "assessment": ratings["assessment"],
        }
    )
    assert ratings["assessment"]["version"] == "evidence-relevance/2"
    return round(ratings["relevance_score"] * 100)


RATE = channel("financing", ["loan"], products=["CL_PRODUCT_LOA_MARK"])
ACTIVITY = channel(
    "activity", ["okved"], relation="within", depth=3, affected_okved="46.75"
)


def test_rate_decision_for_most_borrowers_scores_low():
    rate = score(candidate([RATE], "loan", audiences={"specific": 0, "any": 90}))
    assert 40 <= rate <= 50


def test_own_activity_scores_high_and_above_rate():
    niche = score(
        candidate([ACTIVITY, RATE], "okved", audiences={"specific": 3, "any": 92})
    )
    rate = score(candidate([RATE], "loan", audiences={"specific": 0, "any": 90}))
    assert niche >= 85 and niche - rate >= 35


def test_score_uses_the_channel_the_bridge_cites():
    # Activity was discovered, but the accepted bridge cites the loan only.
    data = candidate([ACTIVITY, RATE], "loan", audiences={"specific": 3, "any": 92})
    assert score(data) < 50


def test_bridge_outside_discovered_channels_is_not_scored():
    data = candidate([RATE], "loan", audiences={"specific": 0, "any": 90})
    data["ml_payload"]["semantic"]["result"]["company_feature_refs"] = ["region"]
    data["ml_payload"]["business_analysis"]["context"]["company_features"].append(
        {"id": "region"}
    )
    with pytest.raises(ValueError, match="outside_discovery"):
        ratings_for(data)


def test_scores_spread_across_cases():
    cases = [
        candidate(
            [RATE], "loan", audiences={"specific": 0, "any": 90}, modality="forecast"
        ),
        candidate([RATE], "loan", audiences={"specific": 0, "any": 90}),
        candidate(
            [channel("activity", ["okved"], relation="covers", depth=4)],
            "okved",
            audiences={"specific": 20, "any": 20},
            modality="proposed",
        ),
        candidate(
            [
                channel(
                    "counterparty", ["pay"], counterparty_side="suppliers", share=0.3
                )
            ],
            "pay",
            audiences={"specific": 10, "any": 10},
        ),
        candidate([ACTIVITY], "okved", audiences={"specific": 2, "any": 2}),
    ]
    scores = [score(c) for c in cases]
    assert scores == sorted(scores) and len(set(scores)) == len(scores)


def test_legacy_cards_keep_v1():
    data = deepcopy(example())
    assert ratings_for(data)["assessment"]["version"] == "evidence-relevance/1"


def test_okved_cited_with_a_rate_fact_scores_as_financing():
    activity = dict(ACTIVITY, event_fact_ids=["sector_fact"])
    rate = dict(RATE, event_fact_ids=["f"])
    data = candidate([activity, rate], "okved", audiences={"specific": 3, "any": 92})
    data["ml_payload"]["semantic"]["result"]["company_feature_refs"] = ["okved", "loan"]
    assert score(data) < 50


def test_unconfirmed_geography_halves_the_channel():
    local = dict(ACTIVITY, geography="registration_region_match")
    remote = dict(ACTIVITY, geography="unconfirmed")
    near = score(candidate([local], "okved", audiences={"specific": 3, "any": 3}))
    far = score(candidate([remote], "okved", audiences={"specific": 3, "any": 3}))
    assert near - far == 20
