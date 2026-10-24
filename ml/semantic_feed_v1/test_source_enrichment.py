import pytest

from ml.semantic_feed_v1.source_enrichment import digest, source_context


def make(**changes):
    news = {
        "id": "n1",
        "url": "https://example.org/a",
        "title": "Новость о ставке",
        "published_at": "2026-10-22T00:00:00Z",
        "family": "key_rate",
        "evidence_gap": "Policy content absent",
    }
    fetch = {
        "id": "n1",
        "url": news["url"],
        "resolved_url": news["url"],
        "raw_sha256": digest(b"article"),
        "fetched_at": "2026-10-25T12:00:00Z",
        "http_status": 200,
        "raw_path": "raw.html",
        "fetch_error": None,
        "robots": {"allowed": True},
    }
    fetch.update(changes)
    return source_context(
        news,
        fetch,
        b"article",
        ["Первый факт.", "Второй факт."],
        title=news["title"],
        canonical_url=news["url"],
        source_date="2026-10-23",
    )


def test_exact_quote_offsets_and_date_conflict_preserved():
    context = make()
    assert context["status"] == "verified_article"
    assert context["identity_check"]["date_conflict"] is True
    assert context["added_facts"] == []
    for span in context["paragraphs"]:
        assert context["body"][span["start"] : span["end"]] == span["quote"]
    assert make()["context_id"] == context["context_id"]


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"http_status": 404}, "unavailable"),
        ({"robots": {"allowed": False}}, "unavailable"),
        ({"paywall": True}, "partial_paywall"),
        ({"resolved_url": "https://example.org/"}, "identity_unverified"),
    ],
)
def test_inaccessible_or_paywalled_source_not_full_article(changes, status):
    assert make(**changes)["status"] == status


def test_source_and_raw_identity_required():
    with pytest.raises(ValueError, match="source identity"):
        make(id="other")
    with pytest.raises(ValueError, match="hash"):
        make(raw_sha256="wrong")
    with pytest.raises(ValueError, match="timezone"):
        make(fetched_at="2026-10-25T12:00:00")
