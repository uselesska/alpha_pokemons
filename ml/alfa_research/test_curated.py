"""Committed bank excerpts: valid against the catalog, routed by topic, newest view wins."""

import json

from ml.alfa_research import ROOT, retrieve
from ml.alfa_research.curated import EXCERPTS
from ml.alfa_research.curated import retrieve as curated

CATALOG = json.loads(
    (ROOT / "data/alfa-research/catalog.json").read_text(encoding="utf-8")
)


def event(event_type, subject, *quotes):
    return {
        "event_type": event_type,
        "subject": subject,
        "facts": [{"quote": q} for q in quotes],
    }


def test_every_excerpt_matches_catalog():
    items = {i["id"]: i for i in CATALOG["items"]}
    record = json.loads(EXCERPTS.read_text(encoding="utf-8"))
    for excerpt in record["excerpts"]:
        meta = items[excerpt["document_id"]]
        assert set(excerpt["topics"]) <= set(meta["topics"])
        assert 1 <= excerpt["page"] <= meta["pages"]
        assert 0 < len(excerpt["quote"]) <= 1000


def test_key_rate_event_gets_latest_bank_forecast():
    found = curated(
        event(
            "key_rate",
            "ключевая ставка",
            "Банк России сохранил ключевую ставку на уровне 14% годовых",
        ),
        "2026-10-24T10:00:00+03:00",
    )
    refs = [e.id for e in found]
    assert "alfa:key_rate_0911#p1" in refs
    # The July 13.5% view is superseded by the September view on the same claim.
    assert all("13,5%." not in e.text for e in found)
    assert all(e.kind == "bank" and e.source["historical"] for e in found)


def test_documents_published_after_the_news_are_not_used():
    found = curated(
        event("key_rate", "ключевая ставка", "ставку сохранили"),
        "2026-08-01T00:00:00+00:00",
    )
    assert all(e.source["date"] <= "2026-08-01" for e in found)


def test_unrelated_event_gets_no_bank_view():
    assert (
        curated(
            event("other", "спорт", "футбольный клуб выиграл матч"),
            "2026-10-24T00:00:00+00:00",
        )
        == []
    )


def test_default_v2_retrieval_falls_back_to_excerpts():
    found = retrieve(
        event("inflation", "инфляция", "цены на бензин выросли за неделю"),
        "2026-10-24T00:00:00+00:00",
        context_version="alfa-reviewed-context/2",
    )
    assert found and len(found) <= 2
    assert all(e.source["context_version"] == "alfa-curated-excerpts/1" for e in found)


def test_committed_excerpts_follow_the_facts_for_every_event_type():
    """Same import-and-rouble text: the shipped path must not depend on the type."""
    text = (
        "Импорт товаров вырос, торговый баланс ухудшился, курс рубля ослаб: "
        "ослабление рубля и импорт товаров влияют на цены"
    )
    found = {
        kind: [
            e.id
            for e in retrieve(
                event(kind, "Импорт и курс рубля", text),
                "2026-10-24T10:00:00+03:00",
                context_version="alfa-reviewed-context/2",
            )
        ]
        for kind in ("currency", "regulation", "sanctions", "logistics")
    }
    assert found["currency"]
    assert (
        found["regulation"]
        == found["sanctions"]
        == found["logistics"]
        == found["currency"]
    )
