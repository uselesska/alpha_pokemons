import json
from pathlib import Path

import httpx

from ml.news_events_v1.contracts import Extraction, NewsSnapshot
from ml.news_events_v1.eval.evaluate import evaluate, metrics
from ml.news_events_v1.eval.freeze_labels import freeze
from ml.news_events_v1.extractor import Extractor, ProcessingError
from ml.news_events_v1.pipeline import baseline


def test_metrics_count_errors_and_abstentions():
    news = NewsSnapshot(
        id="cbr_0123456789ab",
        source_id="cbr",
        url="https://cbr.ru/a",
        title="Инфляция выросла до 10%",
        published_at="2026-10-23T00:00:00Z",
    )
    examples = [
        {
            "news": news.model_dump(),
            "expected": {
                "event_types": ["key_rate"],
                "assertion_statuses": ["occurred"],
                "answerable": True,
                "facts": [{"field": "title", "quote": news.title}],
            },
        }
    ]
    result = metrics(examples, {news.id: baseline(news)})
    assert result["category_accuracy"] == {
        "numerator": 0,
        "denominator": 1,
        "value": 0.0,
    }
    assert result["category_macro_f1"] == 0
    assert result["answerable_coverage"]["value"] == 1
    assert result["abstention_precision"]["value"] is None
    examples[0]["expected"]["event_types"] = ["key_rate", "inflation"]
    assert metrics(examples, {news.id: baseline(news)})["category_macro_f1"] == 1


def test_frozen_labels_and_offline_report(tmp_path):
    labels = Path("ml/news_events_v1/eval/labels.json")
    examples = json.loads(labels.read_text(encoding="utf-8"))["examples"]
    assert len(examples) == 40
    assert sum(e["split"] == "control" for e in examples) == 15
    assert all(e["review"] == "self_reviewed" for e in examples)
    result = evaluate(labels, tmp_path / "report.json")
    assert result["all"]["items"] == 40
    assert result["model_quality"] == "UNVERIFIED"
    reproduced = tmp_path / "labels.json"
    freeze(Path("data/news-snapshot/news.jsonl"), reproduced)
    assert reproduced.read_bytes() == labels.read_bytes()


def test_evaluation_rejects_forged_derived_tags(tmp_path):
    import pytest

    labels = Path("ml/news_events_v1/eval/labels.json")
    examples = json.loads(labels.read_text(encoding="utf-8"))["examples"]
    events = [baseline(NewsSnapshot.model_validate(e["news"])) for e in examples]
    events[0].countries = ["INVENTED"]
    predictions = tmp_path / "predictions.jsonl"
    predictions.write_text(
        "\n".join(e.model_dump_json() for e in events), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="derived fields mismatch"):
        evaluate(labels, tmp_path / "report.json", predictions)


def test_synthetic_cases_through_fake_transport(tmp_path):
    cases = json.loads(
        Path("ml/news_events_v1/eval/synthetic.json").read_text(encoding="utf-8")
    )
    assert len(cases) == 8
    for index, case in enumerate(cases):
        news = NewsSnapshot.model_validate(case["news"])
        client = httpx.Client(
            transport=httpx.MockTransport(
                lambda r, c=case: httpx.Response(
                    200,
                    json={
                        "choices": [{"message": {"content": json.dumps(c["response"])}}]
                    },
                )
            )
        )
        extractor = Extractor(tmp_path / str(index), run_id="synthetic", http=client)
        if case["expected"] == "invalid_response":
            import pytest

            with pytest.raises(ProcessingError, match="invalid_response"):
                extractor.process(news)
        else:
            event = extractor.process(news)
            assert event.status == case["expected"]
            assert Extraction.model_validate(case["response"]).facts == event.facts
            if case["name"] == "duplicate":
                assert extractor.process(news).processing.cache_hit
