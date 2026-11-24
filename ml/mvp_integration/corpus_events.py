"""Night Event Corpus as an event source for the existing background pipeline.

MVP v2 link: when the corpus has already extracted and verified events for a news
version, the background stage uses them instead of a new paid extraction. Discovery,
Semantic, Analyst/Gate/Critic and publication stay exactly as in v1.

Not worse than v1 by construction:
- `ML_EVENT_SOURCE` defaults to `extract` (v1). `corpus_first` must be set explicitly.
- A news version without a completed corpus job with at least one verifiable event
  falls back to the v1 extraction. Corpus failures (in the 24 Nov server run most
  versions ended failed or needs_review) therefore never remove a v1 event.
- Waiting for the nightly corpus is bounded by `ML_CORPUS_WAIT_MINUTES` (default 0:
  never delay a card; the corpus is used whenever it is already there).
- Every quotation is re-checked against the exact news text and offsets each time
  the events are used; a mismatch is an integrity error, not a silent fix.
"""

import os
import re
from datetime import UTC, datetime, timedelta

from psycopg import sql

from ml.semantic_feed_v1.semantic import fingerprint

SOURCE = "night_event_corpus/1"
OPEN_JOB = ("pending", "running", "retryable_failure")
JURISDICTION = "Не указана в корпусе событий; юрисдикцию компании не выводить."


def mode():
    value = os.environ.get("ML_EVENT_SOURCE", "extract")
    if value not in ("extract", "corpus_first"):
        raise ValueError("unsupported_event_source")
    return value


def schema():
    return os.environ.get("ML_CORPUS_SCHEMA", "night_event_corpus")


def wait_limit():
    return timedelta(minutes=int(os.environ.get("ML_CORPUS_WAIT_MINUTES", "0")))


def event_type(payload):
    """Corpus category -> existing event type (bank research topics depend on it)."""
    quotes = " ".join(f["quote"] for f in payload["facts"]) + " " + payload["subject"]
    category = payload["category"]
    if category == "monetary_policy":
        return "key_rate"
    if category == "prices":
        return (
            "inflation"
            if re.search(r"инфляц|потребительск", quotes, re.IGNORECASE)
            else ("commodity_prices")
        )
    if category == "trade":
        return (
            "sanctions" if re.search(r"санкц", quotes, re.IGNORECASE) else "regulation"
        )
    if category == "labour":
        return "labour_market"
    return category  # logistics, regulation, corporate, other: same names


def build(payload, news, corpus_event_id):
    """One v1-format event in canonical key order, or None if no quote verifies."""
    facts = []
    for fact in payload["facts"]:
        text = news.title if fact["field"] == "title" else news.body
        if text[fact["start"] : fact["end"]] != fact["quote"] or not fact["quote"]:
            continue
        facts.append(
            {
                "field": fact["field"],
                "quote": fact["quote"],
                "assertion_status": payload["modality"],
                "start": fact["start"],
                "end": fact["end"],
            }
        )
    if not facts:
        return None
    gaps = list(payload.get("uncertainty") or [])[:19]
    if len(facts) < len(payload["facts"]):
        gaps.append(
            "Часть цитат корпуса не совпала с текстом версии новости и отброшена."
        )
    event = {
        "schema_version": "fulltext-event/1",
        "status": "ok",
        "event_type": event_type(payload),
        "assertion_status": payload["modality"],
        "subject": payload["subject"],
        "jurisdiction": JURISDICTION,
        "temporal_status": payload.get("event_date_text") or "Дата события не указана",
        "facts": facts[:12],
        "information_gaps": gaps,
        "news_id": news.id,
        "source_ref": "news:" + news.id,
        "url": news.url,
        "source_version": fingerprint(news.model_dump()),
        "chunk_start": 0,
        "event_source": SOURCE,
        "corpus_event_id": corpus_event_id,
    }
    event["event_id"] = news.id + ":" + fingerprint(event)[:16]
    return event


KEYS = (
    "schema_version",
    "status",
    "event_type",
    "assertion_status",
    "subject",
    "jurisdiction",
    "temporal_status",
    "facts",
    "information_gaps",
    "news_id",
    "source_ref",
    "url",
    "source_version",
    "chunk_start",
    "event_source",
    "corpus_event_id",
)
FACT_KEYS = ("field", "quote", "assertion_status", "start", "end")


def canonical(saved, news):
    """Re-verify stored corpus events and restore the key order JSONB loses.

    Semantic prompts embed events as JSON text, so key order is part of the exact
    request cache key. Quotes, offsets, source hash and event_id are all checked.
    """
    events = []
    for stored in saved:
        if stored.get("event_source") != SOURCE or set(stored) != {*KEYS, "event_id"}:
            raise ValueError("common_artifact_integrity_error")
        event = {key: stored[key] for key in KEYS}
        event["facts"] = [
            {key: fact[key] for key in FACT_KEYS} for fact in stored["facts"]
        ]
        for fact in event["facts"]:
            text = news.title if fact["field"] == "title" else news.body
            if text[fact["start"] : fact["end"]] != fact["quote"]:
                raise ValueError("common_artifact_integrity_error")
        if event["source_version"] != fingerprint(news.model_dump()):
            raise ValueError("common_artifact_integrity_error")
        event["event_id"] = news.id + ":" + fingerprint(event)[:16]
        if event["event_id"] != stored["event_id"]:
            raise ValueError("common_artifact_integrity_error")
        events.append(event)
    return events


def lookup(conn, news_version_id, news, *, published_at=None):
    """('events', [...]) | ('wait', None) | ('fallback', reason)."""
    name = schema()
    present = conn.execute(
        "SELECT to_regclass(%s) AS t", (name + ".source_refs",)
    ).fetchone()
    if not present or not (present["t"] if isinstance(present, dict) else present[0]):
        return "fallback", "corpus_not_installed"
    jobs = conn.execute(
        sql.SQL(
            """SELECT id,status FROM {}.jobs WHERE news_version_id=%s
        ORDER BY (status='completed') DESC, finished_at DESC NULLS LAST, id DESC"""
        ).format(sql.Identifier(name)),
        (news_version_id,),
    ).fetchall()
    rows = [dict(j) if not isinstance(j, dict) else j for j in jobs]
    done = next((j for j in rows if j["status"] == "completed"), None)
    if done:
        refs = conn.execute(
            sql.SQL(
                """SELECT s.event_id, v.payload FROM {schema}.source_refs s
            JOIN {schema}.event_versions v
              ON v.event_id=s.event_id AND v.version=s.event_version
            WHERE s.job_id=%s AND s.news_version_id=%s ORDER BY s.event_id"""
            ).format(schema=sql.Identifier(name)),
            (done["id"], news_version_id),
        ).fetchall()
        events = []
        for ref in refs:
            ref = dict(ref) if not isinstance(ref, dict) else ref
            event = build(ref["payload"], news, ref["event_id"])
            if event is not None:
                events.append(event)
        if events:
            return "events", events
        return "fallback", "corpus_no_verifiable_event"
    if any(j["status"] in OPEN_JOB for j in rows):
        age = datetime.now(UTC) - datetime.fromisoformat(
            published_at or news.published_at
        )
        if age < wait_limit():
            return "wait", None
    return "fallback", "corpus_not_completed"
