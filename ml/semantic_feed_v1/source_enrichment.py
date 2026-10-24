"""Immutable, offline source-context records; no fetching or model dispatch."""

import hashlib
import re
from datetime import datetime

VERSION = "source-context/1"


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def normalize_title(value: str) -> str:
    return re.sub(r"\W+", " ", value.casefold()).strip()


def source_context(news, fetch, raw, paragraphs, *, title, canonical_url, source_date):
    """Attach exact article paragraphs to a frozen publication without rewriting it."""
    if digest(raw) != fetch["raw_sha256"]:
        raise ValueError("raw source hash mismatch")
    if fetch["url"] != news["url"] or fetch["id"] != news["id"]:
        raise ValueError("source identity mismatch")
    if datetime.fromisoformat(fetch["fetched_at"]).tzinfo is None:
        raise ValueError("retrieval time must be timezone-aware")
    body = "\n\n".join(paragraphs)
    title_matches = normalize_title(news["title"]) in normalize_title(title)
    identity = {
        "requested_url_exact": True,
        "resolved_url_exact": fetch["resolved_url"] == news["url"],
        "canonical_url": canonical_url,
        "canonical_url_exact": canonical_url == news["url"] if canonical_url else None,
        "title_matches": title_matches,
        "source_title": title,
        "snapshot_published_at": news["published_at"],
        "source_published_date": source_date,
        "date_checked": source_date is not None,
        "date_conflict": source_date != news["published_at"][:10]
        if source_date
        else None,
    }
    if fetch["http_status"] != 200 or fetch["robots"].get("allowed") is not True:
        status = "unavailable"
    elif (
        not body.strip()
        or not title_matches
        or not identity["resolved_url_exact"]
        or canonical_url
        and not identity["canonical_url_exact"]
        or not source_date
    ):
        status = "identity_unverified"
    elif fetch.get("paywall"):
        status = "partial_paywall"
    else:
        status = "verified_article"
    body_hash = digest(body.encode())
    context_id = digest((news["id"] + fetch["raw_sha256"] + body_hash).encode())
    offset = 0
    spans = []
    for index, quote in enumerate(paragraphs):
        end = offset + len(quote)
        spans.append(
            {
                "id": f"paragraph:{index}",
                "field": "body",
                "start": offset,
                "end": end,
                "quote": quote,
                "source_ref": f"{VERSION}:{context_id}:paragraph:{index}",
            }
        )
        offset = end + 2
    return {
        "schema_version": VERSION,
        "context_id": context_id,
        "news_id": news["id"],
        "url": news["url"],
        "resolved_url": fetch["resolved_url"],
        "fetched_at": fetch["fetched_at"],
        "http_status": fetch["http_status"],
        "status": status,
        "raw_sha256": fetch["raw_sha256"],
        "raw_path": fetch["raw_path"],
        "body_sha256": body_hash,
        "body": body,
        "identity_check": identity,
        "paragraphs": spans,
        "added_facts": [],
        "family": news["family"],
        "evidence_gap": news["evidence_gap"],
        "fetch_error": fetch["fetch_error"],
        "robots": fetch["robots"],
        "review_provenance": "implementer source inspection; not independent human labels",
    }
