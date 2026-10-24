"""Saved-event worker. No extractor, network client, baseline or published Insight writer."""

import hashlib
import json
import unicodedata
from datetime import timedelta
from pathlib import Path

from ml.company_event_matching_v1.matching import rank, read_events
from ml.news_events_v1.contracts import NewsSnapshot
from ml.news_events_v1.pipeline import to_annotation

MATCHER_VERSION = "company-event-matching/1-p01"


def lead(body):
    """Match ingest/snapshot.Lead, including its UTF-8 byte-index sentence rule."""
    text = " ".join(body.split())
    if len(text) <= 500:
        return text
    cut = text[:500]
    index = max(cut.rfind(c) for c in ".!?…")
    if index >= 0 and len(cut[:index].encode()) >= len(cut.encode()) // 2:
        return cut[: index + 1]
    index = cut.rfind(" ")
    if index > 0:
        cut = cut[:index]
        while cut and (
            cut[-1].isspace() or unicodedata.category(cut[-1]).startswith("P")
        ):
            cut = cut[:-1]
    return cut + "…"


def snapshot(row):
    published = row["published_at"]
    categories = row["categories"]
    return NewsSnapshot(
        id=row["id"],
        source_id=row["source_id"],
        url=row["url"],
        title=row["title"],
        lead=lead(row["body"]),
        published_at=published if isinstance(published, str) else published.isoformat(),
        date_guessed=bool(row["date_guessed"]),
        lang=row["lang"],
        categories=json.loads(categories)
        if isinstance(categories, str)
        else categories,
    )


def seed_demo(store, news, cluster_id):
    """Explicit SQLite-only seed; never invent IDs in a real backend database."""
    if not store.sqlite:
        raise ValueError("demo seed is SQLite-only")
    with store.transaction():
        store.execute(
            "INSERT INTO event_clusters(id) VALUES (?) ON CONFLICT DO NOTHING",
            (cluster_id,),
        )
        store.execute(
            """INSERT INTO news(id,source_id,url,title,body,published_at,date_guessed,cluster_id,lang,categories)
            VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
            (
                news.id,
                news.source_id,
                news.url,
                news.title,
                news.lead,
                news.published_at,
                news.date_guessed,
                cluster_id,
                news.lang,
                json.dumps(news.categories),
            ),
        )
        now = store.now().isoformat()
        store.execute(
            """INSERT INTO enrichment_jobs(news_id,enqueued_at,available_at)
            VALUES (?,?,?) ON CONFLICT DO NOTHING""",
            (news.id, now, now),
        )


def claim(store, lease_seconds=300):
    if lease_seconds <= 0:
        raise ValueError("positive lease required")
    with store.transaction():
        now = store.now()
        store.execute(
            """UPDATE enrichment_jobs SET status='failed',finished_at=?,
            lease_expires_at=NULL,last_error='retry_limit'
            WHERE attempts>=3 AND ((status='running' AND lease_expires_at<=?)
                OR (status='queued' AND available_at<=?))""",
            (now.isoformat(), now.isoformat(), now.isoformat()),
        )
        suffix = "" if store.sqlite else " FOR UPDATE SKIP LOCKED"
        row = store.execute(
            """SELECT * FROM enrichment_jobs
            WHERE (status='queued' AND available_at <= ?)
               OR (status='running' AND lease_expires_at <= ?)
            ORDER BY priority DESC,enqueued_at,news_id LIMIT 1"""
            + suffix,
            (now.isoformat(), now.isoformat()),
        ).fetchone()
        if row is None:
            return None
        token = row["attempts"] + 1
        store.execute(
            """UPDATE enrichment_jobs SET status='running',attempts=?,started_at=?,
            lease_expires_at=?,finished_at=NULL WHERE news_id=?""",
            (
                token,
                now.isoformat(),
                (now + timedelta(seconds=lease_seconds)).isoformat(),
                row["news_id"],
            ),
        )
        return row["news_id"], token


def owned(store, job):
    suffix = "" if store.sqlite else " FOR UPDATE"
    row = store.execute(
        "SELECT * FROM enrichment_jobs WHERE news_id=?" + suffix, (job[0],)
    ).fetchone()
    if row is None or row["status"] != "running" or row["attempts"] != job[1]:
        return False
    expiry = row["lease_expires_at"]
    return (
        str(expiry) > str(store.now().isoformat())
        if store.sqlite
        else expiry > store.now()
    )


def finish(store, job, annotation, cards, input_versions):
    with store.transaction():
        if not owned(store, job):
            return False
        columns = list(annotation)
        values = []
        for column in columns:
            value = annotation[column]
            if column in ("facts", "payload") or (
                store.sqlite and isinstance(value, list)
            ):
                value = store.json(value)
            values.append(value)
        store.execute(
            "INSERT INTO news_annotations ("
            + ",".join(columns)
            + ") VALUES ("
            + ",".join("?" for _ in columns)
            + ") ON CONFLICT(news_id) DO UPDATE SET "
            + ",".join(
                f"{c}=excluded.{c}"
                for c in columns
                if c not in {"news_id", "embedding", "embedding_model", "severity"}
            )
            + ",updated_at=CURRENT_TIMESTAMP",
            values,
        )
        now = store.now().isoformat()
        for card in cards:
            input_version = input_versions[card["company_id"]]
            key = hashlib.sha256(
                f"{job[0]}:{card['company_id']}:{input_version}".encode()
            ).hexdigest()
            store.execute(
                """INSERT INTO insight_candidates
                (idempotency_key,news_id,company_id,cluster_id,payload,provenance,processing,
                 matcher_version,input_version,verification_status,created_at,updated_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(idempotency_key)
                DO UPDATE SET updated_at=excluded.updated_at""",
                (
                    key,
                    job[0],
                    card["company_id"],
                    int(card["event_id"]),
                    store.json(card),
                    card["provenance"],
                    store.json(card["processing"]),
                    MATCHER_VERSION,
                    input_version,
                    "review_required",
                    now,
                    now,
                ),
            )
        store.execute(
            """UPDATE enrichment_jobs SET status='done',finished_at=?,
            lease_expires_at=NULL,last_error=NULL WHERE news_id=?""",
            (now, job[0]),
        )
        return True


def fail(store, job, code, transient=False):
    with store.transaction():
        if not owned(store, job):
            return False
        now = store.now()
        retry = transient and job[1] < 3
        store.execute(
            """UPDATE enrichment_jobs SET status=?,finished_at=?,lease_expires_at=NULL,
            available_at=?,last_error=? WHERE news_id=?""",
            (
                "queued" if retry else "failed",
                None if retry else now.isoformat(),
                (now + timedelta(seconds=30)).isoformat(),
                code,
                job[0],
            ),
        )
        return True


def process_one(store, events_path, profiles):
    job = claim(store)
    if job is None:
        return {"status": "idle"}
    try:
        row = store.execute("SELECT * FROM news WHERE id=?", (job[0],)).fetchone()
        news = snapshot(row)
        path = Path(events_path)
        if path.is_dir():
            path = path / (news.id + ".jsonl")
        if not path.is_file():
            fail(store, job, "missing_saved_event")
            return {
                "status": "failed",
                "code": "missing_saved_event",
                "news_id": job[0],
            }
        events = read_events(path, {news.id: news})
        if len(events) != 1 or events[0].processing.model == "offline-keyword-baseline":
            raise ValueError("exactly one saved extraction required")
        event = events[0]
        if event.processing.date_guessed != news.date_guessed:
            raise ValueError("date provenance mismatch")
        cluster = str(row["cluster_id"])
        cards = [
            card
            for profile in profiles
            for card in rank(profile, events, {news.id: news}, {news.id: cluster})
        ]
        versions = {
            profile["company_id"]: hashlib.sha256(
                json.dumps(
                    {
                        "news": news.model_dump(),
                        "cluster": cluster,
                        "event": event.model_dump(),
                        "profile": profile,
                        "matcher": MATCHER_VERSION,
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            for profile in profiles
        }
        saved = finish(store, job, to_annotation(event), cards, versions)
        return {
            "status": "done" if saved else "lease_lost",
            "news_id": job[0],
            "candidates": len(cards) if saved else 0,
            "event_status": event.status,
        }
    except (ValueError, KeyError, TypeError):
        fail(store, job, "invalid_input")
        return {"status": "failed", "code": "invalid_input", "news_id": job[0]}
    except store.transient_errors:
        fail(store, job, "storage_unavailable", transient=True)
        return {
            "status": "retry" if job[1] < 3 else "failed",
            "code": "storage_unavailable",
            "news_id": job[0],
        }
