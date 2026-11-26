"""Night Event Corpus as an event source for the existing background pipeline.

MVP v2 link: when the corpus has already extracted and verified events for a news
version, the background stage uses them instead of a new paid extraction. Discovery,
Semantic, Analyst/Gate/Critic and publication stay exactly as in v1.

Not worse than v1 by construction:
- `ML_EVENT_SOURCE` defaults to `extract` (v1). `corpus_first` must be set explicitly.
- A news version without a completed corpus job with at least one verifiable event
  falls back to the v1 extraction. Corpus failures (in the 24 Nov server run most
  versions ended failed or needs_review) therefore never remove a v1 event.
- Waiting for the corpus is bounded by `ML_CORPUS_WAIT_MINUTES`, counted from when the
  news version was stored (default 0: never delay a card).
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
        if (
            not 0 <= fact["start"] < fact["end"] <= len(text)
            or text[fact["start"] : fact["end"]] != fact["quote"]
            or not fact["quote"]
        ):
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


_corpus_conn = None


def corpus_connection(conn):
    """The corpus database: ML_CORPUS_DATABASE_URL if set, else the product's own.

    The night corpus is deployed on radar_ml_dev while cards are built on the
    product database. A separate read-only connection bridges the two.
    """
    global _corpus_conn
    dsn = os.environ.get("ML_CORPUS_DATABASE_URL")
    if not dsn:
        return conn, False
    if _corpus_conn is None or _corpus_conn.closed:
        import psycopg
        from psycopg.conninfo import conninfo_to_dict, make_conninfo
        from psycopg.rows import dict_row

        # Keep any options from the DSN (e.g. search_path) and add read-only.
        options = conninfo_to_dict(dsn).get("options", "")
        _corpus_conn = psycopg.connect(
            make_conninfo(
                dsn,
                options=(
                    options + " -c default_transaction_read_only=on"
                    " -c statement_timeout=15000"
                ).strip(),
            ),
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=10,
        )
    return _corpus_conn, True


def _rows(cursor):
    return [dict(r) if not isinstance(r, dict) else r for r in cursor.fetchall()]


def _installed(corpus):
    present = corpus.execute(
        "SELECT to_regclass(%s) AS t", (schema() + ".source_refs",)
    ).fetchone()
    return bool(present and (present["t"] if isinstance(present, dict) else present[0]))


def corpus_versions(conn, corpus, external, news_version_id):
    """Corpus-side ids of the same stored news version (same source id and Go hash)."""
    if not external:
        return [news_version_id]
    own = conn.execute(
        "SELECT source_news_id,input_hash FROM news_input_versions WHERE id=%s",
        (news_version_id,),
    ).fetchone()
    if not own:
        return []
    own = dict(own) if not isinstance(own, dict) else own
    return [
        r["id"]
        for r in _rows(
            corpus.execute(
                """SELECT id FROM news_input_versions
                WHERE source_news_id=%s AND input_hash=%s ORDER BY id""",
                (own["source_news_id"], own["input_hash"]),
            )
        )
    ]


def lookup(conn, news_version_id, news, *, since=None):
    """('events', [...]) | ('wait', None) | ('fallback', reason)."""
    corpus, external = corpus_connection(conn)
    name = schema()
    if not _installed(corpus):
        return "fallback", "corpus_not_installed"
    ids = corpus_versions(conn, corpus, external, news_version_id)
    if not ids:
        return "fallback", "corpus_has_no_such_version"
    rows = _rows(
        corpus.execute(
            sql.SQL(
                """SELECT id,news_version_id,status FROM {}.jobs WHERE news_version_id=ANY(%s)
            ORDER BY (status='completed') DESC, finished_at DESC NULLS LAST, id DESC"""
            ).format(sql.Identifier(name)),
            (ids,),
        )
    )
    done = next((j for j in rows if j["status"] == "completed"), None)
    if done:
        refs = _rows(
            corpus.execute(
                sql.SQL(
                    """SELECT s.event_id, v.payload FROM {schema}.source_refs s
                JOIN {schema}.event_versions v
                  ON v.event_id=s.event_id AND v.version=s.event_version
                WHERE s.job_id=%s AND s.news_version_id=%s ORDER BY s.event_id"""
                ).format(schema=sql.Identifier(name)),
                (done["id"], done["news_version_id"]),
            )
        )
        events = []
        for ref in refs:
            # Quotes are checked against the product's own copy of the text.
            event = build(ref["payload"], news, ref["event_id"])
            if event is not None:
                events.append(event)
        if events:
            return "events", events
        return "fallback", "corpus_no_verifiable_event"
    if any(j["status"] in OPEN_JOB for j in rows):
        # Age of the stored version (when it reached the product), not of the article.
        start = since or datetime.fromisoformat(news.published_at)
        age = datetime.now(UTC) - start
        if age < wait_limit():
            return "wait", None
    return "fallback", "corpus_not_completed"


def import_news(conn, *, days=None, limit=20):
    """Bring news the corpus already turned into events into the product pipeline.

    Only for articles the product has never stored: a new source_news_id gets the
    corpus copy (same payload and Go input_hash), so the background picks it up like
    any collected version. An article the product already has is never given another
    version here: that would replace the product's text and requeue its cards.
    """
    corpus, external = corpus_connection(conn)
    if not external or not _installed(corpus):
        return 0
    days = (
        days if days is not None else int(os.environ.get("ML_CORPUS_IMPORT_DAYS", "7"))
    )
    candidates = _rows(
        corpus.execute(
            sql.SQL(
                """SELECT DISTINCT ON (n.source_news_id) n.source_news_id,
                n.schema_version,n.input_hash,n.payload
            FROM news_input_versions n
            JOIN {s}.jobs j ON j.news_version_id=n.id AND j.status='completed'
            JOIN {s}.source_refs r ON r.job_id=j.id AND r.news_version_id=n.id
            WHERE n.created_at > now() - make_interval(days => %s)
            ORDER BY n.source_news_id, n.id DESC"""
            ).format(s=sql.Identifier(schema())),
            (days,),
        )
    )
    if not candidates:
        return 0
    known = {
        r["source_news_id"]
        for r in _rows(
            conn.execute(
                "SELECT DISTINCT source_news_id FROM news_input_versions WHERE source_news_id=ANY(%s)",
                ([c["source_news_id"] for c in candidates],),
            )
        )
    }
    from psycopg.types.json import Jsonb

    added = 0
    for row in candidates:
        if row["source_news_id"] in known or added >= limit:
            continue
        inserted = conn.execute(
            """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING id""",
            (
                row["source_news_id"],
                row["schema_version"],
                row["input_hash"],
                Jsonb(row["payload"]),
            ),
        ).fetchone()
        added += bool(inserted)
    return added
