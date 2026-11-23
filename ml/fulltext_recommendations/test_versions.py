"""New preparation and discovery never alter historical request versions."""

import json

import pytest

from ml.fulltext_recommendations import discover, extract
from ml.fulltext_recommendations.test_pipeline import FakeInference, item  # noqa: F401


def test_prepared_extraction_offsets_point_into_original(item):
    prefix = (
        "Регистрация пройдена успешно!\n"
        "Пожалуйста, перейдите по ссылке из письма, отправленного на\n"
    )
    original = item.news.body
    news = item.news.model_copy(
        update={
            "source_id": "prime",
            "id": "prime_123456abcdef",
            "body": prefix + original,
        }
    )
    inference = FakeInference()
    events = extract(news, inference, prepared=True)
    assert news.body == prefix + original
    for event in events:
        assert event["preparation_fingerprint"]
        for fact in event["facts"]:
            source = news.title if fact["field"] == "title" else news.body
            assert source[fact["start"] : fact["end"]] == fact["quote"]
            if fact["field"] == "body":
                assert fact["start"] >= len(prefix)
    assert (
        "Fulltext extraction prompt/2"
        in inference.requests[0]["messages"][0]["content"]
    )
    legacy = FakeInference()
    extract(news, legacy)
    assert (
        "Fulltext extraction prompt/2"
        not in legacy.requests[0]["messages"][0]["content"]
    )
    assert legacy.requests[0] != inference.requests[0]


def test_discovery_excludes_supply_and_tax_rate_false_financing(item):
    for title in ("Поставки товаров увеличились", "Предложено повысить ставку НДС"):
        news = item.news.model_copy(update={"title": title, "body": title})
        assert "financing_research" in discover(item.company_profile, news)
        assert "financing_research" not in discover(
            item.company_profile, news, version="fulltext-discovery/2"
        )
    news = item.news.model_copy(
        update={
            "title": "Ключевая ставка сохранена",
            "body": "Ключевая ставка сохранена",
        }
    )
    assert "financing_research" in discover(
        item.company_profile, news, version="fulltext-discovery/2"
    )


def test_prepared_spans_pack_once_and_disallow_cross_gap_quote(item, monkeypatch):
    first, removed, second = "Первая фраза.", "Служебный блок.", "Вторая фраза."
    news = item.news.model_copy(update={"body": first + removed + second})
    preparation = {
        "version": "fulltext-preparation/1",
        "fingerprint": "test",
        "spans": [
            {"start": 0, "text": first},
            {"start": len(first + removed), "text": second},
        ],
    }
    monkeypatch.setattr(
        "ml.fulltext_recommendations.preparation.prepare", lambda _: preparation
    )

    class Spans(FakeInference):
        def complete(self, request):
            result = json.loads(super().complete(request))
            result["facts"] = [
                {"field": "body", "quote": text, "assertion_status": "occurred"}
                for text in (first, second)
            ]
            return json.dumps(result)

    inference = Spans()
    events = extract(news, inference, prepared=True)
    assert len(inference.requests) == 1
    assert [f["start"] for f in events[0]["facts"]] == [0, len(first + removed)]
    with pytest.raises(ValueError, match="event_quote_crosses_preparation_gap"):
        extract(news, FakeInference(), prepared=True)


def test_prepared_extraction_cache_is_bound_to_source_date_and_content(item, tmp_path):
    from threading import Event
    from types import SimpleNamespace

    from ml.fulltext_recommendations.inference import Inference

    context = SimpleNamespace(cancelled=Event(), remaining_seconds=60)
    fake = FakeInference()

    def inference():
        instance = Inference(context, live=True, storage=tmp_path)
        instance.runner = SimpleNamespace(
            complete=lambda request, _: fake.complete(request)
        )
        instance.client = SimpleNamespace(timeout=None)
        return instance

    expected = extract(item.news, inference(), prepared=True)
    calls = len(fake.requests)
    assert calls > 0
    replay = inference()
    assert extract(item.news, replay, prepared=True) == expected
    assert len(fake.requests) == calls
    assert replay.receipts and all(r["cache_hit"] for r in replay.receipts)
    offline = Inference(context, storage=tmp_path)
    for changes in (
        {"published_at": "2030-01-01T00:00:00Z"},
        {"source_id": "another", "id": "another_0123456789ab"},
        {"body": item.news.body + " Исправление."},
    ):
        with pytest.raises(ValueError, match="offline_cache_miss"):
            extract(item.news.model_copy(update=changes), offline, prepared=True)
