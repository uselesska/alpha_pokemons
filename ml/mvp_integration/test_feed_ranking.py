from types import SimpleNamespace

from radar_ai.schemas.insight import Ranking

from ml.mvp_integration.feed_ranking import ranking_for
from ml.mvp_integration.test_scoring import example


def test_reading_priority_requires_evidence_for_exposure_and_role():
    candidate = example()
    payload = candidate["ml_payload"]
    payload["event"]["event_type"] = "key_rate"
    semantic = payload["semantic"]["result"]
    sector_ref = "profile:U_1:raw.MAINOKVED_CODE"
    loan_ref = "profile:U_1:raw.CL_PRODUCT_LOA_MARK"
    semantic["company_feature_refs"] = [sector_ref]
    analysis = payload["business_analysis"]
    analysis["context"]["facts"] = [{"id": "event-fact", "kind": "news"}]
    item = SimpleNamespace(
        company_id="U_1",
        role="cfo",
        company_profile={"raw": {"CL_PRODUCT_LOA_MARK": "1.0"}},
        news=SimpleNamespace(source_id="cbr_press"),
    )
    sector = ranking_for(candidate, item)
    assert sector["components"] == {
        "company_match": 24,
        "modality": 16,
        "source": 4,
        "company_evidence": 3,
        "role_action": 0,
    }
    semantic["company_feature_refs"] += [loan_ref] * 2
    active = ranking_for(candidate, item)
    assert active["score"] - sector["score"] == 6
    analysis["draft"]["actions"] = [
        {"feature_ids": [loan_ref], "evidence_ids": ["unsupported-fact"]}
    ]
    assert ranking_for(candidate, item) == active
    analysis["draft"]["actions"][0]["evidence_ids"] = ["event-fact"]
    role_linked = ranking_for(candidate, item)
    assert role_linked["score"] - active["score"] == 4
    assert Ranking.model_validate(role_linked).score == role_linked["score"]
    candidate["sources"] = [{"id": "news:reprint"}] * 20
    assert ranking_for(candidate, item) == role_linked
    item.role = "ceo"
    assert ranking_for(candidate, item) == active
    payload["event"]["assertion_status"] = "forecast"
    assert ranking_for(candidate, item)["components"]["company_evidence"] == 4
    item.company_profile["raw"]["CL_PRODUCT_LOA_MARK"] = "0"
    assert ranking_for(candidate, item)["components"]["company_evidence"] == 3


def test_validated_card_keeps_new_priority_separate_from_impact():
    from datetime import UTC, datetime

    import pytest

    from ml.fulltext_recommendations import run
    from ml.fulltext_recommendations.test_pipeline import FakeInference
    from ml.fulltext_recommendations.test_pipeline import item as item_fixture
    from ml.mvp_integration.presentation import present
    from ml.mvp_integration.scoring import ratings_for

    item = item_fixture.__wrapped__()
    item.news.body = "Ставка: 15%. " + item.news.body
    result, _ = run(item, FakeInference())
    candidate = result["candidate"]
    ratings = ratings_for(candidate, item)
    created_at = datetime(2026, 11, 25, tzinfo=UTC)
    card = present(candidate, item, ratings=ratings, created_at=created_at)
    assert card["ranking"] == ratings["ranking"]
    assert card["impact"]["score"] == 0
    forged = dict(
        ratings, ranking=dict(ratings["ranking"], score=ratings["ranking"]["score"] + 1)
    )
    with pytest.raises(ValueError, match="ranking_does_not_match_evidence"):
        present(candidate, item, ratings=forged, created_at=created_at)
