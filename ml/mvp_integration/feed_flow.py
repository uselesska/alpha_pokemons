"""On-demand news selection for one authenticated company/role, never a matrix."""

import json
import os
import re
import sqlite3
from datetime import UTC, datetime
from functools import lru_cache

from psycopg.types.json import Jsonb

from ml.fulltext_recommendations import discover
from ml.fulltext_recommendations.contracts import News
from ml.fulltext_recommendations.inference import ROOT, STATE
from ml.mvp_integration.bounded_inference import MAX_REQUESTS
from ml.mvp_integration.intake import submit
from ml.semantic_feed_v1.semantic import fingerprint


def ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_feed_contexts (
        company_id text NOT NULL, role text NOT NULL, user_id text NOT NULL,
        last_requested timestamptz NOT NULL DEFAULT now(), last_news_id bigint NOT NULL DEFAULT 0,
        job_ids bigint[] NOT NULL DEFAULT '{}', PRIMARY KEY(company_id,role))""")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS ml_feed_job_origins(job_id bigint PRIMARY KEY REFERENCES recommendation_jobs(id),origin text NOT NULL CHECK(origin IN ('user','background')))"
    )


@lru_cache(maxsize=1)
def profiles():
    return {
        p["company_id"]: p
        for p in map(
            json.loads,
            (ROOT / "company_profiles_v1/results/company_profiles.jsonl")
            .read_text()
            .splitlines(),
        )
    }


def remaining():
    from ml.mvp_integration.live_policy import effective_remaining

    return effective_remaining(MAX_REQUESTS)


CORPUS = STATE / "ml063a-event-corpus/corpus.sqlite3"


@lru_cache(maxsize=1)
def failed_sources():
    """Known failed versions of the historical corpus; absent corpus excludes nothing."""
    path = CORPUS
    if not path.exists():
        return set()
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        return {
            source
            for (source,) in db.execute(
                "SELECT source_version FROM items WHERE run_id='corpus-ml063a-final' AND status <> 'extracted'"
            )
        }


def import_corpus(conn):
    path = CORPUS
    if not path.exists():
        return
    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        for (raw,) in db.execute(
            "SELECT news FROM items WHERE run_id='corpus-ml063a-final'"
        ):
            news = json.loads(raw)
            conn.execute(
                """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
                VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (news["id"], news["schema_version"], fingerprint(news), Jsonb(news)),
            )


def request_feed(conn, user, *, automatic=False, manual=False, background=False):
    ensure(conn)
    uid, role = user["company_id"], user["business_role"]
    if uid not in profiles():
        raise ValueError("company_not_in_supported_profiles")
    if background:
        from ml.mvp_integration.live_policy import background_open

        if not background_open():
            return {"queued": 0, "job_ids": [], "state": "background_paused"}
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (uid + ":" + role,)
    )
    prior = conn.execute(
        "SELECT * FROM ml_feed_contexts WHERE company_id=%s AND role=%s", (uid, role)
    ).fetchone()
    if prior:
        busy = conn.execute(
            "SELECT count(*) AS n FROM recommendation_jobs WHERE id=ANY(%s) AND status IN ('queued','running')",
            (prior["job_ids"],),
        ).fetchone()["n"]
        seconds = (datetime.now(UTC) - prior["last_requested"]).total_seconds()
        if (
            busy
            or (not manual and not automatic)
            or seconds < (900 if automatic else 60)
        ):
            return {
                "queued": busy,
                "job_ids": prior["job_ids"],
                "state": "processing" if busy else "ready",
            }
    if remaining() == 0:
        from ml.mvp_integration.gateway import configured

        conn.execute(
            """INSERT INTO ml_feed_contexts(company_id,role,user_id)
            VALUES(%s,%s,%s) ON CONFLICT(company_id,role) DO UPDATE SET last_requested=now()""",
            (uid, role, user["id"]),
        )
        state = "budget_limit" if configured() else "llm_not_configured"
        return {"queued": 0, "job_ids": [], "state": state}
    rows = conn.execute("""SELECT DISTINCT ON (source_news_id) id,payload FROM news_input_versions
        WHERE coalesce(payload->>'body','')<>'' ORDER BY source_news_id,id DESC""").fetchall()
    done = {
        r["id"]
        for r in conn.execute(
            "SELECT news_input_version_id AS id FROM recommendation_jobs WHERE company_id=%s AND role=%s",
            (uid, role),
        )
    }
    published = {
        r["url"]
        for r in conn.execute(
            "SELECT card#>>'{sources,0,url}' AS url FROM insights WHERE company_id=%s AND role=%s AND status='published'",
            (uid, role),
        )
    }
    profile = profiles()[uid]
    from ml.mvp_integration.background import VERSION
    from ml.mvp_integration.background import ensure as common_ensure

    common_ensure(conn)
    stages = {
        r["news_id"]: r
        for r in conn.execute(
            """SELECT c.news_id,c.status AS extraction_status,p.status AS semantic_status
            FROM ml_common_news c LEFT JOIN ml_common_pairs p ON p.news_id=c.news_id
            AND p.version=c.version AND p.company_id=%s AND p.profile_hash=%s WHERE c.version=%s""",
            (uid, fingerprint(profile), VERSION),
        )
    }
    selected = []
    for row in rows:
        stage = stages.get(row["id"], {})
        if stage.get("semantic_status") in ("rejected", "failed") or stage.get(
            "extraction_status"
        ) in ("insufficient", "failed", "ineligible"):
            continue
        if automatic and prior and row["id"] <= prior["last_news_id"]:
            continue
        if (
            row["id"] in done
            or row["payload"]["url"] in published
            or fingerprint(row["payload"]) in failed_sources()
        ):
            continue
        news = News.model_validate(row["payload"])
        if (
            news.date_guessed
            or news.text_origin not in ("article", "feed_content")
            or len(news.body) < 200
        ):
            continue
        reasons = discover(profile, news, version="fulltext-discovery/2")
        if not reasons:
            continue
        # Research shortlist only: these rules never declare relevance.
        industry = any(r.startswith("subject_activity:") for r in reasons)
        labour = "employer_research" in reasons
        financing = "financing_research" in reasons
        priority = 6 * industry + 3 * labour + financing
        if labour and re.search(
            r"зарплат|рын\w* труда|дефицит\w* кадр", news.title, re.IGNORECASE
        ):
            priority += 4
        readiness = (
            2
            if stage.get("semantic_status") == "ready"
            else int(stage.get("extraction_status") == "ready")
        )
        selected.append((readiness, priority, news.published_at, row["id"], news))
    selected.sort(key=lambda row: row[:3], reverse=True)
    if published and not prior and not manual:
        selected = []
    jobs = []
    # Two publications, at most one per URL, for this context only.
    urls = set()
    for _, _, _, _, news in selected:
        if news.url in urls:
            continue
        jobs.append(submit(conn, news, profile, role))
        conn.execute(
            "INSERT INTO ml_feed_job_origins(job_id,origin) VALUES(%s,%s) ON CONFLICT DO NOTHING",
            (jobs[-1], "background" if background else "user"),
        )
        urls.add(news.url)
        if len(jobs) >= (1 if background else 2):
            break
    latest = max((r["id"] for r in rows), default=0)
    conn.execute(
        """INSERT INTO ml_feed_contexts(company_id,role,user_id,last_news_id,job_ids)
        VALUES(%s,%s,%s,%s,%s) ON CONFLICT(company_id,role) DO UPDATE SET
        user_id=excluded.user_id,last_requested=now(),last_news_id=excluded.last_news_id,job_ids=excluded.job_ids""",
        (uid, role, user["id"], latest, jobs),
    )
    return {
        "queued": len(jobs),
        "job_ids": jobs,
        "state": "processing" if jobs else "no_candidates",
    }


def schedule_new(conn):
    """Only contexts actually requested by a user; only newly collected inputs."""
    ensure(conn)
    from ml.mvp_integration.live_policy import background_open

    if not background_open():
        return
    latest = conn.execute(
        "SELECT coalesce(max(id),0) AS id FROM news_input_versions"
    ).fetchone()["id"]
    contexts = conn.execute(
        "SELECT company_id,role AS business_role,user_id AS id FROM ml_feed_contexts WHERE last_requested<now()-interval '15 minutes' AND last_news_id<%s LIMIT 10",
        (latest,),
    ).fetchall()
    for user in contexts:
        request_feed(conn, user, automatic=True, background=True)


def enrich_background(conn):
    """Enrich existing feeds only, one background item at a time, before reset."""
    from ml.mvp_integration.live_policy import background_open

    if not background_open():
        return
    if conn.execute(
        "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running') LIMIT 1"
    ).fetchone():
        return
    users = conn.execute("""SELECT DISTINCT ON (u.company_id,u.business_role) u.id,u.company_id,u.business_role
        FROM users u JOIN insights i ON i.company_id=u.company_id AND i.role=u.business_role AND i.status='published'
        LEFT JOIN ml_feed_contexts c ON c.company_id=u.company_id AND c.role=u.business_role
        WHERE u.active AND (c.last_requested IS NULL OR c.last_requested<now()-interval '15 minutes')
        ORDER BY u.company_id,u.business_role LIMIT 1""").fetchall()
    for user in users:
        request_feed(conn, user, manual=True, background=True)


if __name__ == "__main__":
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        if (
            not conn.execute("SELECT current_schema() AS name")
            .fetchone()["name"]
            .startswith("mvp_smoke")
        ):
            raise ValueError("local_demo_required")
        import_corpus(conn)
        ensure(conn)
        print("Corpus imported without inference; feed contexts ready.")
