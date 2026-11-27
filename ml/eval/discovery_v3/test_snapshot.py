from ml.eval.discovery_v3.snapshot import normalize
from ml.fulltext_recommendations import (
    PREPARED_PIPELINE_VERSION,
    assess_event,
    extract,
    features,
)
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as fixture_item
from ml.mvp_integration.background import VERSION, pack
from ml.semantic_feed_v1.semantic import fingerprint


def test_snapshot_revalidates_exact_positive_without_a_model():
    item = fixture_item.__wrapped__()
    item.pipeline_version = PREPARED_PIPELINE_VERSION
    inference = FakeInference()
    event = extract(item.news, inference)[0]
    validation, trace, errors = assess_event(
        item, event, features(item.company_profile), inference
    )
    assert validation["result"]["decision"] in {"direct", "supported_conditional"}
    news = item.news.model_dump()
    news_artifact = pack([event], [])
    semantic_artifact = pack(
        [
            {
                "validation": validation,
                "trace": trace,
                "errors": errors,
            }
        ],
        [
            {
                "request_fingerprint": fingerprint(trace["identity"]["request"]),
                "response_hash": trace["raw_fingerprint"],
            }
        ],
    )
    raw = {
        "database": "radar_ml_dev",
        "tables": {},
        "news": [{"id": "1", "input_hash": "source", "payload": news}],
        "commonNews": [
            {
                "news_id": "1",
                "status": "ready",
                "source_hash": fingerprint(news),
                "artifact": news_artifact,
                "artifact_hash": fingerprint(news_artifact),
            }
        ],
        "pairs": [
            {
                "news_id": "1",
                "company_id": item.company_id,
                "profile_hash": fingerprint(item.company_profile),
                "version": VERSION,
                "status": "ready",
                "reasons": [],
                "priority": 0,
                "artifact": semantic_artifact,
                "artifact_hash": fingerprint(semantic_artifact),
            }
        ],
        "corpus": [],
        "jobCounts": [],
        "counts": {"events": 0},
    }

    snapshot = normalize(raw, [item.company_profile])
    assert snapshot["news"][0]["events"] == [event]
    assert snapshot["positives"][0]["event_fingerprint"] == fingerprint(event)

    raw["commonNews"][0]["artifact_hash"] = "incorrect"
    snapshot = normalize(raw, [item.company_profile])
    assert snapshot["news"][0]["artifact_status"] == "invalid_event_artifact"
    assert snapshot["positives"] == []
