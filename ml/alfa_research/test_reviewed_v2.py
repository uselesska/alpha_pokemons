"""Synthetic transcriptions: v2 must never alter legacy review semantics."""

import json

import pytest

from ml.alfa_research import VERSION_V2, retrieve, sha256


@pytest.fixture
def corpus(tmp_path):
    catalog = {"items": []}
    excerpts = []

    def add(
        doc="test",
        day="2026-09-11",
        quote="Спрос на товары остается высоким.",
        topics=None,
        key="demand",
    ):
        topics = topics or ["consumer_demand"]
        meta = {
            "id": doc,
            "file": doc + ".pdf",
            "date": day,
            "pages": 1,
            "topics": topics,
            "stale": False,
        }
        pdf = tmp_path / meta["file"]
        pdf.write_bytes(b"synthetic source PDF")
        stem = tmp_path / (doc + "-p1")
        files = {
            suffix: stem.with_suffix(suffix)
            for suffix in (".png", ".ocr.txt", ".reviewed.txt")
        }
        files[".png"].write_bytes(b"synthetic original image")
        files[".ocr.txt"].write_text("unreviewed OCR", encoding="utf-8")
        files[".reviewed.txt"].write_text(quote, encoding="utf-8")
        excerpt = {
            "document_id": doc,
            "page": 1,
            "page_count": 1,
            "date": day,
            "quote": quote,
            "topics": topics,
            "claim_key": key,
            "assertion_status": "opinion",
            "source_kind": "bank_opinion",
            "sha256": sha256(pdf),
            "image_sha256": sha256(files[".png"]),
            "ocr_sha256": sha256(files[".ocr.txt"]),
            "transcription_sha256": sha256(files[".reviewed.txt"]),
            "review_method": "visual_original",
        }
        catalog["items"].append(meta)
        excerpts.append(excerpt)
        return meta, excerpt, files

    def search(
        event_type="consumer_demand",
        subject="Спрос на товары",
        published="2026-10-25T00:00:00Z",
    ):
        (tmp_path / "reviewed.json").write_text(
            json.dumps({"schema_version": VERSION_V2, "excerpts": excerpts}),
            encoding="utf-8",
        )
        return retrieve(
            {
                "event_type": event_type,
                "subject": subject,
                "facts": [{"quote": subject}],
            },
            published,
            storage=tmp_path,
            source_dir=tmp_path,
            catalog=catalog,
            context_version=VERSION_V2,
        )

    return add, search, tmp_path


def test_explicit_v2_separate_transcript_and_history(corpus):
    add, search, directory = corpus
    _, excerpt, _ = add()
    evidence = search()[0]
    assert evidence.id == "alfa:test#p1"
    assert evidence.text == excerpt["quote"]
    assert evidence.source["context_version"] == VERSION_V2
    assert evidence.source["historical"] is True
    assert evidence.source["source_kind"] == "bank_opinion"
    assert evidence.source["original_ocr_sha256"] == excerpt["ocr_sha256"]
    # A v2 manifest cannot silently become evidence for a legacy pipeline.
    with pytest.raises(ValueError, match="unsupported_bank_review_version"):
        retrieve({}, "2026-10-25", storage=directory, catalog={"items": []})


@pytest.mark.parametrize(
    "mutation",
    ["pdf", "image", "ocr", "transcript", "quote", "page", "status", "review"],
)
def test_tampered_provenance_fails_closed(corpus, mutation):
    add, search, directory = corpus
    _, excerpt, files = add()
    if mutation == "pdf":
        (directory / "test.pdf").write_bytes(b"changed source")
    elif mutation in {"image", "ocr", "transcript"}:
        suffix = {"image": ".png", "ocr": ".ocr.txt", "transcript": ".reviewed.txt"}[
            mutation
        ]
        files[suffix].write_bytes(b"changed artifact")
    elif mutation == "quote":
        excerpt["quote"] = "Несуществующая цитата."
    elif mutation == "page":
        excerpt["page"] = 2
    elif mutation == "status":
        excerpt["assertion_status"] = "occurred"
    else:
        excerpt["review_method"] = "ocr_confident"
    with pytest.raises(ValueError, match="bank_provenance_mismatch"):
        search()


def test_latest_available_view_supersedes_same_claim(corpus):
    add, search, _ = corpus
    add("old", "2026-08-01", "Спрос на товары растет.")
    add("new", "2026-09-01", "Спрос на товары охлаждается.")
    assert [e.id for e in search()] == ["alfa:new#p1"]
    assert [e.id for e in search(published="2026-08-15")] == ["alfa:old#p1"]


def test_month_only_date_and_stale(corpus):
    add, search, _ = corpus
    meta, _, _ = add(day="2026-08")
    assert search(published="2026-08-15") == []
    assert search()[0].source["date_precision"] == "month"
    meta["stale"] = True
    assert search() == []


def test_commodity_identity_and_bond_subject(corpus):
    add, search, _ = corpus
    add(topics=["fuel_prices"], quote="Цены на топливо растут.")
    assert search("commodity_prices", "Цены на золото растут") == []
    assert search("commodity_prices", "Цены на топливо растут")
    add("bonds", topics=["bonds", "ofz"], quote="Доходность ОФЗ меняется.", key="bond")
    assert [e.id for e in search("other", "Доходность ОФЗ выросла")] == [
        "alfa:bonds#p1"
    ]
    assert search("corporate", "Компания открыла офис") == []


def test_limit_and_reported_fact_are_explicit(corpus):
    add, search, _ = corpus
    for index in range(3):
        _, excerpt, _ = add(str(index), key=str(index))
        excerpt.update(assertion_status="occurred", source_kind="reported_macro_fact")
    result = search()
    assert len(result) == 2
    assert all(
        e.kind == "bank" and e.source["source_kind"] == "reported_macro_fact"
        for e in result
    )


def test_bank_view_follows_the_facts_not_the_extracted_type(corpus):
    add, search, _ = corpus
    add(
        "fx",
        topics=["rub_usd", "imports"],
        quote="Ослабление рубля и пошлины удорожают импорт.",
        key="fx",
    )
    text = "Пошлины на импорт растут, ослабление рубля удорожает ввоз"
    found = {
        kind: [e.id for e in search(kind, text)]
        for kind in ("currency", "regulation", "sanctions", "logistics")
    }
    assert found["currency"] == ["alfa:fx#p1"]
    assert (
        found["regulation"]
        == found["sanctions"]
        == found["logistics"]
        == ["alfa:fx#p1"]
    )


def test_text_only_topic_needs_a_closer_wording_match(corpus):
    add, search, _ = corpus
    add(
        "fx",
        topics=["rub_usd", "imports"],
        quote="Ослабление рубля и пошлины удорожают импорт.",
        key="fx",
    )
    # One shared word ("импорт") is enough only when the type implies the topic.
    assert search("currency", "Компании наращивают импорт")
    assert search("regulation", "Компании наращивают импорт") == []
    assert search("regulation", "Изменён порядок ввоза: пошлины на импорт")
