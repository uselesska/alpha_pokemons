"""On-demand news selection for one authenticated company/role, never a matrix."""

import json
import os
import sqlite3
from datetime import UTC, datetime
from functools import lru_cache

from psycopg.types.json import Jsonb
from pydantic import ValidationError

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
    # Visits are tracked apart from generation: opening the feed keeps the
    # context active for background preparation even when nothing new is queued.
    conn.execute(
        "ALTER TABLE ml_feed_contexts ADD COLUMN IF NOT EXISTS last_visited timestamptz"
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
            if not automatic:
                conn.execute(
                    "UPDATE ml_feed_contexts SET last_visited=now() WHERE company_id=%s AND role=%s",
                    (uid, role),
                )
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
    rows = conn.execute("""SELECT id,payload FROM current_news_inputs
        WHERE coalesce(payload->>'body','')<>'' ORDER BY source_news_id,id DESC""").fetchall()
    done = {
        r["id"]
        for r in conn.execute(
            "SELECT news_input_version_id AS id FROM recommendation_jobs WHERE company_id=%s AND role=%s",
            (uid, role),
        )
    }
    published = conn.execute(
        "SELECT 1 FROM current_insights WHERE company_id=%s AND role=%s AND status='published' LIMIT 1",
        (uid, role),
    ).fetchone()
    profile = profiles()[uid]
    from ml.event_scope_v1 import discovery as event_discovery
    from ml.mvp_integration.background import (
        VERSION,
        foreign_macro,
        is_macro,
        macro_used,
        portfolio_hash,
        promote_for_company,
        record_selection,
        requeue,
        rerunnable_jobs,
        shortlist,
    )
    from ml.mvp_integration.background import ensure as common_ensure

    common_ensure(conn)
    v4 = event_discovery.enabled()
    # A refusal finished before event-discovery/4 confirmed the pair does not
    # make the news "done": it is rerun once on the confirmed evidence.
    reruns = rerunnable_jobs(conn, uid, role) if v4 else {}
    # Matches computed against older profiles say nothing until rematched.
    current_portfolio = portfolio_hash() if v4 else None
    done -= set(reruns)
    if v4 and not background:
        # Stored matches that missed the shared cap get this company's
        # Semantic queued now; the feed below may also take them directly.
        promote_for_company(conn, uid)
    stages = {
        r["news_id"]: r
        for r in conn.execute(
            """SELECT c.news_id,c.status AS extraction_status,p.status AS semantic_status,
            p.reasons,p.priority,s.status AS scope_status,s.portfolio_hash,
            m.macro AS match_macro,m.priority AS match_priority
            FROM ml_common_news c LEFT JOIN ml_common_pairs p ON p.news_id=c.news_id
            AND p.version=c.version AND p.company_id=%s AND p.profile_hash=%s
            LEFT JOIN ml_common_scopes s ON s.news_id=c.news_id AND s.version=c.version
            LEFT JOIN (SELECT news_id,version,bool_and(macro) AS macro,max(priority) AS priority
              FROM ml_event_matches WHERE company_id=%s AND profile_hash=%s
              GROUP BY news_id,version) m ON m.news_id=c.news_id AND m.version=c.version
            WHERE c.version=%s""",
            (uid, fingerprint(profile), uid, fingerprint(profile), VERSION),
        )
    }
    selected = []
    for row in rows:
        stage = stages.get(row["id"], {})
        if v4 and not isinstance(stage.get("reasons"), dict):
            # A text-shortlist pair (rejected, superseded or ready under the old
            # context) says nothing about event-discovery/4 for this company.
            stage = {**stage, "semantic_status": None, "reasons": None}
        if stage.get("semantic_status") in (
            "rejected",
            "failed",
            "superseded",
        ) or stage.get("extraction_status") in ("insufficient", "failed", "ineligible"):
            continue
        if automatic and prior and row["id"] <= prior["last_news_id"]:
            continue
        if row["id"] in done or fingerprint(row["payload"]) in failed_sources():
            continue
        try:
            news = News.model_validate(row["payload"])
        except ValidationError:
            continue  # register_news records the rejected version and its reason
        if (
            news.date_guessed
            or news.text_origin not in ("article", "feed_content")
            or len(news.body) < 200
        ):
            continue
        reasons = stage.get("reasons")
        if v4 and isinstance(reasons, dict):
            # Queued by event-discovery/4: the channel Semantic used decides
            # once known, the predicted one before that.
            macro = reasons.get("used_macro", reasons["macro"])
            rank = stage["priority"]
        elif v4 and stage.get("match_priority") is not None:
            # Matched but outside the shared paid queue: offered all the same.
            macro, rank = stage["match_macro"], stage["match_priority"]
        elif (
            v4
            and stage.get("scope_status") == "ready"
            and stage.get("portfolio_hash") == current_portfolio
        ):
            continue  # complete scope matched against these profiles: no channel
        elif v4 and stage.get("scope_status") == "incomplete":
            # The scope request has an unknown paid outcome and is never sent
            # again automatically, so a job would end the same way. The news
            # waits for reconciliation instead of taking a feed slot.
            continue
        else:
            # Not prepared yet: a text prefilter only; the job itself is gated
            # by event-discovery/4 before any Semantic call.
            reasons, rank = shortlist(profile, news)
            if not reasons or foreign_macro(news, reasons):
                continue
            macro = is_macro(reasons)
        readiness = (
            2
            if stage.get("semantic_status") == "ready"
            else int(stage.get("extraction_status") == "ready")
        )
        selected.append(
            (readiness, macro, rank, news.published_at, row["id"], row["payload"])
        )
    # A confirmed company link goes first; then specific before economy-wide
    # news, then the discovery priority; a cached extraction only breaks ties.
    selected.sort(
        key=lambda row: (row[0] == 2, not row[1], row[2], row[0], row[3]), reverse=True
    )
    if published and not prior and not manual:
        selected = []
    jobs = []
    # Two publications, at most one per URL and one economy-wide, for this context.
    urls = set()
    macro_taken = macro_used(conn, uid, role) if v4 else False
    for _, macro, _, _, news_id, payload in selected:
        url = payload["url"]
        if url in urls or (macro and macro_taken):
            continue
        if news_id in reruns:
            jobs.append(requeue(conn, reruns[news_id]))
        else:
            jobs.append(submit(conn, payload, profile, role))
        origin = "background" if background else "user"
        conn.execute(
            "INSERT INTO ml_feed_job_origins(job_id,origin) VALUES(%s,%s) ON CONFLICT DO NOTHING",
            (jobs[-1], origin),
        )
        if v4:
            record_selection(conn, jobs[-1], uid, role, news_id, bool(macro), origin)
            macro_taken = macro_taken or bool(macro)
        urls.add(url)
        if len(jobs) >= (1 if background else 2):
            break
    latest = max((r["id"] for r in rows), default=0)
    conn.execute(
        """INSERT INTO ml_feed_contexts(company_id,role,user_id,last_news_id,job_ids,last_visited)
        VALUES(%s,%s,%s,%s,%s,CASE WHEN %s THEN NULL ELSE now() END)
        ON CONFLICT(company_id,role) DO UPDATE SET
        user_id=excluded.user_id,last_requested=now(),last_news_id=excluded.last_news_id,
        job_ids=excluded.job_ids,
        last_visited=coalesce(excluded.last_visited,ml_feed_contexts.last_visited)""",
        (uid, role, user["id"], latest, jobs, automatic),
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
        FROM users u JOIN current_insights i ON i.company_id=u.company_id AND i.role=u.business_role AND i.status='published'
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
