import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

from ml.company_event_matching_v1.matching import load_profiles
from ml.news_events_v1.pipeline import read_snapshot
from ml.semantic_feed_v1.service import SemanticService, feed_cards


@pytest.fixture
def service(tmp_path):
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    pipeline = SimpleNamespace(
        source=SimpleNamespace(news=news, by_id={n.id: n for n in news}),
        profiles={p["company_id"]: p for p in profiles},
        dataset={"test": "frozen"},
    )
    return SemanticService(pipeline, tmp_path)


def test_prepare_boundaries_and_feed_partition(service):
    pair = {
        "pair_id": "U_1:event",
        "news_id": "event",
        "event_type": "key_rate",
        "company_id": "U_1",
    }
    run = {
        "run_id": "a" * 32,
        "pairs": [pair],
        "reviews": {},
        "news": {"event": {"title": "Forecast"}},
        "source_fingerprint": {"test": "frozen"},
    }
    service.save(run)
    for ids in ([], ["other"], ["U_1:event"] * 2, "U_1:event", [{}]):
        with pytest.raises(ValueError):
            service.prepare(run["run_id"], ids)
    assert service.prepare(run["run_id"], [pair["pair_id"]])["progress"]["total"] == 1
    with pytest.raises(ValueError):
        service.load("../outside")
    assert feed_cards(run) == []
    run["reviews"][pair["pair_id"]] = {
        "result": {"decision": "thematic_needs_evidence"}
    }
    assert feed_cards(run) == []
    result = {
        "decision": "supported_conditional",
        "event_modality": "forecast",
        "economic_bridge": "Financing channel",
        "realization_conditions": ["Contract reprices"],
        "missing_evidence": [],
        "company_feature_refs": ["profile:U_1:raw.CL_PRODUCT_LOA_MARK"],
        "event_evidence_refs": ["news:event:fact:0"],
        "reviewer_status": "ai_assisted_pending_review",
    }
    run["reviews"][pair["pair_id"]]["result"] = result
    card = feed_cards(run)[0]
    assert card["text"].startswith("Возможно при выполнении условий")
    assert card["event_modality"] == "forecast"
    run["reviews"][pair["pair_id"]]["ai_review"] = {
        "reviewed_result": {"decision": "thematic_needs_evidence"}
    }
    assert feed_cards(run) == []


def test_polling_does_not_interrupt_atomic_run_updates(service):
    run = {"run_id": "b" * 32, "progress": 0}
    service.save(run)

    def write():
        for i in range(30):
            service.save({**run, "progress": i})

    def read():
        for _ in range(60):
            assert service.load(run["run_id"])["progress"] >= 0

    with ThreadPoolExecutor(max_workers=2) as executor:
        for future in [executor.submit(write), executor.submit(read)]:
            future.result()


def test_corpus_service_offline_replay(service, monkeypatch):
    from ml.news_events_v1.contracts import NewsEvent
    from ml.semantic_feed_v1 import service as module
    from ml.semantic_feed_v1.discovery import discover

    fixture = json.loads(
        Path("ml/company_event_matching_v1/ml042/fixtures.json").read_text(
            encoding="utf-8"
        )
    )
    event = NewsEvent.model_validate(
        next(e for e in fixture["events"] if e["event_type"] == "key_rate")
    )
    news = service.pipeline.source.by_id[event.news_id]
    pairs = discover(service.pipeline.profiles["U_19717"], [event], {news.id: news})
    assert pairs
    monkeypatch.setattr(
        module,
        "open_corpus",
        lambda name: SimpleNamespace(
            get=lambda n: (
                {"events": [event.model_dump()]} if n.id == event.news_id else None
            )
        ),
    )
    run = service.discovery("fixture", "U_19717")
    assert run["coverage"]["events"] == 1
    run = service.prepare(run["run_id"], [pairs[0]["pair_id"]])
    service.process(
        run,
        [pairs[0]["pair_id"]],
        complete=lambda *a: pytest.fail("paid dispatch during replay"),
    )
    assert run["state"] == "complete"
    assert run["decision_counts"] == {"verification_unavailable": 1}
    assert run["feed"] == []
    run = service.prepare(run["run_id"], [pairs[0]["pair_id"]])

    def blocked(*args):
        raise ValueError("verified_gateway_pricing_unavailable")

    service.process(run, [pairs[0]["pair_id"]], live=True, complete=blocked)
    assert run["state"] == "error"
    assert run["progress"]["completed"] == 1
    assert (
        run["reviews"][pairs[0]["pair_id"]]["failure_code"]
        == "verified_gateway_pricing_unavailable"
    )
    service.pipeline.dataset = {"test": "changed"}
    with pytest.raises(ValueError, match="identity changed"):
        service.prepare(run["run_id"], [pairs[0]["pair_id"]])
