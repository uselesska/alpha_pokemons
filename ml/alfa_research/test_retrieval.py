"""Synthetic pages only: provenance failures must never reach bank evidence."""

import hashlib
import json

import pytest

from ml.alfa_research import VERSION, retrieve, sha256
from ml.fulltext_recommendations import BANK_PIPELINE_VERSION, run
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item  # noqa: PLC0414 -- pytest fixture re-export


@pytest.fixture
def corpus(tmp_path):
    pdf = tmp_path / "bank.pdf"
    pdf.write_bytes(b"synthetic source PDF bytes")
    image = tmp_path / "test-p1.png"
    image.write_bytes(b"synthetic reviewed page image")
    quote = "Банк России сохранил ключевую ставку."
    meta = {
        "id": "test",
        "file": pdf.name,
        "date": "2026-09-11",
        "pages": 2,
        "topics": ["key_rate"],
        "stale": False,
    }
    catalog = {"items": [meta]}
    pages = {"sha256": sha256(pdf), "pages": [quote, "Другая страница."]}
    (tmp_path / "test.json").write_text(json.dumps(pages), encoding="utf-8")
    excerpt = {
        "document_id": "test",
        "page": 1,
        "quote": quote,
        "topics": ["key_rate"],
        "sha256": sha256(pdf),
        "image_sha256": sha256(image),
        "page_text_sha256": hashlib.sha256(quote.encode()).hexdigest(),
        "review_method": "visual_original",
        "assertion_status": "opinion",
    }
    record = {"schema_version": VERSION, "excerpts": [excerpt]}

    def save():
        (tmp_path / "reviewed.json").write_text(json.dumps(record), encoding="utf-8")

    save()
    event = {
        "event_type": "key_rate",
        "subject": "Ключевая ставка",
        "facts": [{"quote": quote}],
    }

    def search():
        return retrieve(
            event,
            "2026-10-25T00:00:00Z",
            storage=tmp_path,
            source_dir=tmp_path,
            catalog=catalog,
        )

    return event, excerpt, save, search, meta, pdf


def test_historical_exact_page_and_unrelated(corpus):
    event, excerpt, _save, search, meta, _ = corpus
    evidence = search()[0]
    assert evidence.id == "alfa:test#p1"
    assert evidence.text == excerpt["quote"]
    assert evidence.source["date"] == "2026-09-11"
    assert evidence.source["historical"] is True
    meta["stale"] = True
    meta["date"] = "2021-04-15"
    assert search()[0].source["stale"] is True
    event["event_type"] = "sanctions"
    assert search() == []


@pytest.mark.parametrize(
    "mutation", ["wrong_page", "wrong_quote", "unreviewed", "wrong_sha"]
)
def test_invalid_provenance_rejected(corpus, mutation):
    _, excerpt, save, search, _, pdf = corpus
    if mutation == "wrong_page":
        excerpt["page"] = 2
        (pdf.parent / "test-p2.png").write_bytes(b"synthetic reviewed page image")
    elif mutation == "wrong_quote":
        excerpt["quote"] = "Вымышленная позиция."
    elif mutation == "unreviewed":
        excerpt["review_method"] = "ocr_only"
    else:
        pdf.write_bytes(b"changed source")
    save()
    with pytest.raises(ValueError, match="bank_provenance_mismatch"):
        search()


def test_future_source_not_used(corpus):
    _, _, _, search, meta, _ = corpus
    meta["date"] = "2027-01"
    assert search() == []


def test_excerpt_topic_not_whole_document_and_commodity_subtopic(corpus):
    event, excerpt, save, search, meta, _ = corpus
    meta["topics"] += ["fuel_prices", "gold"]
    excerpt["topics"] = ["fuel_prices"]
    save()
    # The document mentions rates, but this reviewed excerpt concerns only fuel.
    assert search() == []
    event["event_type"] = "commodity_prices"
    event["subject"] = "Рост цен на золото"
    assert search() == []
    event["subject"] = "Рост цен на бензин"
    assert len(search()) == 1
    event["subject"] = "Рост цен на сырье"
    assert search() == []


def test_excerpt_topics_must_belong_to_document(corpus):
    _, excerpt, save, search, _, _ = corpus
    excerpt["topics"] = ["gold"]
    save()
    with pytest.raises(ValueError, match="bank_excerpt_topics_mismatch"):
        search()


@pytest.mark.parametrize("changed_status", [False, True])
def test_opt_in_passes_quotes_to_analyst_critic_and_candidate(
    item, corpus, monkeypatch, changed_status
):
    _, _, _, search, _, _ = corpus
    monkeypatch.setattr("ml.alfa_research.retrieve", lambda *args: search())

    class BankInference(FakeInference):
        def complete(self, body):
            raw = super().complete(body)
            if body["response_format"]["json_schema"]["name"] == "analysis":
                context = json.loads(body["messages"][1]["content"])["context"]
                draft = json.loads(raw)
                draft["bank_view"] = [
                    {
                        "text": b["text"],
                        "evidence_ids": [b["id"]],
                        "status": "supported",
                        "assertion_status": b["assertion_status"],
                    }
                    for b in context["bank_position"]
                ]
                if changed_status:
                    for claim in draft["bank_view"]:
                        claim["assertion_status"] = "occurred"
                return json.dumps(draft)
            return raw

    default, _ = run(item, BankInference())
    assert (
        default["candidate"]["ml_payload"]["business_analysis"]["context"][
            "bank_position"
        ]
        == []
    )
    item.pipeline_version = BANK_PIPELINE_VERSION
    fake = BankInference()
    output, trace = run(item, fake)
    if changed_status:
        assert output == {"outcome": "insufficient_data"}
        assert any(
            f["code"] == "bank_assertion_changed"
            for f in trace["analyses"][0]["findings"]
        )
        assert not any(
            request["response_format"]["json_schema"]["name"] == "critic"
            for request in fake.requests
        )
        return
    assert output["outcome"] == "candidate"
    bank = trace["analyses"][0]["context"]["bank_position"]
    assert bank and bank[0]["source"]["historical"] is True
    assert (
        "Позиция Альфа-Банка не подтверждена локальным документом."
        not in trace["analyses"][0]["context"]["data_gaps"]
    )
    assert any(
        "актуальная позиция" in gap
        for gap in trace["analyses"][0]["context"]["data_gaps"]
    )
    assert trace["analyses"][0]["draft"]["bank_view"]
    assert any(s["id"] == "alfa:test#p1" for s in output["candidate"]["sources"])
    from ml.mvp_integration.presentation import present

    card = present(
        output["candidate"],
        item,
        ratings={
            "impact": {"direction": "mixed", "level": "low", "score": 0.0},
            "relevance_score": 0.0,
            "consequence_level": "low",
            "confidence": "low",
        },
    )
    source = next(source for source in card["sources"] if source["id"] == "alfa:test#p1")
    assert source["bank_document"] == {
        "id": "test",
        "date": bank[0]["source"]["date"],
        "page": 1,
        "review_method": "ocr_visual_comparison",
        "assertion_status": "opinion",
    }
    assert card["bank_view"][0]["citations"] == [
        {"source_id": source["id"], "quote": source["excerpt"]}
    ]
    assert (
        output["candidate"]["ml_payload"]["pipeline_version"] == BANK_PIPELINE_VERSION
    )
    assert any(
        "alfa:test#p1" in request["messages"][1]["content"]
        for request in fake.requests
        if request["response_format"]["json_schema"]["name"] == "critic"
    )
