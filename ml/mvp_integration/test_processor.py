import json

import pytest

from ml.mvp_integration import processor
from ml.semantic_feed_v1.semantic import fingerprint


def test_jsonb_profile_recovers_frozen_order_without_changing_values(tmp_path):
    original = {
        "company_id": "U_1",
        "provenance": {"file": "fixture", "sha256": "a" * 64},
    }
    jsonb = json.loads(json.dumps(original, sort_keys=True))
    path = tmp_path / "profiles.jsonl"
    path.write_text(json.dumps(original))
    restored = processor.frozen_profile(jsonb, path=path)
    assert list(restored["provenance"]) == ["file", "sha256"]
    assert fingerprint(restored) == fingerprint(jsonb)


def test_changed_profile_is_never_replaced_by_cached_profile(tmp_path):
    path = tmp_path / "profiles.jsonl"
    path.write_text(json.dumps({"company_id": "U_1", "exposure": "unknown"}))
    with pytest.raises(ValueError, match="frozen_profile_mismatch"):
        processor.frozen_profile(
            {"company_id": "U_1", "exposure": "confirmed"}, path=path
        )


def test_technical_cache_miss_is_worker_failure_not_semantic_refusal(monkeypatch):
    from radar_ai.workers.processing import ProcessingFailure

    from ml.fulltext_recommendations.test_pipeline import Context
    from ml.fulltext_recommendations.test_pipeline import item as item_fixture

    item = item_fixture.__wrapped__()
    monkeypatch.setattr(processor, "frozen_profile", lambda p: p)

    def unavailable(*args):
        raise ValueError("offline_cache_miss")

    monkeypatch.setattr(processor, "run", unavailable)
    with pytest.raises(ProcessingFailure) as error:
        processor.process(item.model_dump(), Context())
    assert error.value.code == "offline_cache_miss"
    assert not error.value.retryable


def test_adapter_never_enables_live_from_environment(monkeypatch):
    from ml.fulltext_recommendations.test_pipeline import Context
    from ml.fulltext_recommendations.test_pipeline import item as item_fixture

    item = item_fixture.__wrapped__()
    observed = []
    original = processor.Inference

    def inference(context, *, live):
        observed.append(live)
        return original(context, live=live)

    monkeypatch.setenv("ML_FULLTEXT_LIVE", "1")
    monkeypatch.setattr(processor, "Inference", inference)
    monkeypatch.setattr(processor, "frozen_profile", lambda p: p)
    monkeypatch.setattr(
        processor, "run", lambda *a: ({"outcome": "not_relevant"}, {"test": True})
    )
    monkeypatch.setattr(processor, "write_new", lambda *a: None)
    assert processor.process(item.model_dump(), Context()) == {
        "outcome": "not_relevant"
    }
    assert observed == [False]
