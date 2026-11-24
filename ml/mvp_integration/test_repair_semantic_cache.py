"""Cache recovery must never turn missing responses into paid retries."""

import json
import sqlite3
from threading import Event
from types import SimpleNamespace

import pytest

from ml.fulltext_recommendations import assess_event, extract, features
from ml.fulltext_recommendations.inference import Inference
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as fixture_item
from ml.mvp_integration import repair_semantic_cache as repair
from ml.semantic_feed_v1.semantic import fingerprint


@pytest.mark.parametrize(
    "prior", [None, "ok", "timeout", "http_error", "marker_only", "missing_ledger"]
)
def test_requeue_only_for_provably_unattempted_request(tmp_path, prior):
    inference = repair.CacheOnlyInference(
        SimpleNamespace(cancelled=Event(), remaining_seconds=120), storage=tmp_path
    )
    request = {"model": "test", "messages": []}
    with pytest.raises(ValueError, match="offline_cache_miss"):
        inference.complete(request)
    key = fingerprint(request)
    assert inference.missing_key == key
    ledger = tmp_path / "ledger.sqlite3"
    if prior != "missing_ledger":
        with sqlite3.connect(ledger) as db:
            db.execute("CREATE TABLE attempts (case_id text,status text)")
            if prior in ("ok", "timeout", "http_error"):
                db.execute("INSERT INTO attempts VALUES (?,?)", (key, prior))
    if prior == "marker_only":
        marker = tmp_path / "attempted" / (key + ".json")
        marker.parent.mkdir()
        marker.write_text("{}")
    assert repair.unattempted(inference, ledger) is (prior is None)
    assert inference.runner is None and inference.client is None


def test_missing_cache_leaves_failure_without_provider_dispatch(tmp_path, monkeypatch):
    item = fixture_item.__wrapped__()
    events = extract(item.news, FakeInference())
    monkeypatch.setattr(repair.bg, "unpack", lambda row: {})
    monkeypatch.setattr(repair.bg, "replay_events", lambda *args: (events, []))
    context = SimpleNamespace(cancelled=Event(), remaining_seconds=120)
    inference = Inference(context, live=False, storage=tmp_path)
    row = {
        "payload": item.news.model_dump(),
        "source_hash": fingerprint(item.news.model_dump()),
        "company_id": item.company_id,
        "news_artifact": {},
        "news_artifact_hash": "unused",
    }
    with pytest.raises(ValueError, match="offline_cache_miss"):
        repair.recover(row, item.company_profile, inference)
    assert inference.runner is None
    assert inference.client is None
    assert inference.receipts == []
    assert not (tmp_path / "attempted").exists()


def test_repair_real_cache_path_binds_envelope_without_network(tmp_path, monkeypatch):
    item = fixture_item.__wrapped__()
    item.pipeline_version = "fulltext-role-alfa/2"
    events = extract(item.news, FakeInference())
    monkeypatch.setattr(repair.bg, "unpack", lambda row: {})
    monkeypatch.setattr(repair.bg, "replay_events", lambda *args: (events, []))

    class Saved(FakeInference):
        def complete(self, body):
            data = json.loads(super().complete(body))
            data.pop("company_id")
            data.pop("schema_version")
            raw = json.dumps(data)
            cache = tmp_path / "cache" / (fingerprint(body) + ".json")
            cache.parent.mkdir(exist_ok=True)
            cache.write_text(
                json.dumps(
                    {
                        "request": body,
                        "response": raw,
                        "response_hash": fingerprint(raw),
                    }
                )
            )
            return raw

    assess_event(item, events[0], features(item.company_profile), Saved())
    inference = Inference(
        SimpleNamespace(cancelled=Event(), remaining_seconds=120),
        live=False,
        storage=tmp_path,
    )
    row = {
        "payload": item.news.model_dump(),
        "source_hash": fingerprint(item.news.model_dump()),
        "company_id": item.company_id,
        "news_artifact": {},
        "news_artifact_hash": "unused",
    }
    status, data = repair.recover(row, item.company_profile, inference)
    assert status == "ready"
    assert (
        data[0]["validation"]["identity_binding"]["added_fields"]["company_id"]
        == item.company_id
    )
    assert all(r["cache_hit"] for r in inference.receipts)
    assert len(inference.receipts) == 1
    assert inference.runner is None and inference.client is None
