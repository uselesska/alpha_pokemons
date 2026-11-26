"""Durable common-stage queue: news -> events -> company decision -> role jobs.

The paid policy is unchanged. Cache-only progress continues after the background
deadline. Failed/uncertain provider attempts are never silently retried.
"""

import os
import re
import time
from datetime import UTC, datetime, timedelta
from threading import Event
from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from ml.event_scope_v1 import discovery as event_discovery
from ml.event_scope_v1.scope import COMPLETE as SCOPE_COMPLETE
from ml.event_scope_v1.scope import event_scope
from ml.fulltext_recommendations import (
    assess_event,
    discover,
    extract,
    features,
    semantic_context,
    validate_semantic,
)
from ml.fulltext_recommendations.contracts import News
from ml.fulltext_recommendations.inference import Inference
from ml.mvp_integration import corpus_events
from ml.mvp_integration.feed_flow import failed_sources, profiles
from ml.mvp_integration.intake import submit
from ml.mvp_integration.trace_bridge import verify_receipts
from ml.semantic_feed_v1.discovery import SUBJECTS
from ml.semantic_feed_v1.semantic import fingerprint

VERSION = "background-common/1"
PILOT_VERSION = "event-discovery/3"
PILOT_DATABASE = "radar_discovery_v3"
FULL_PILOT_DATABASE = "radar_discovery_v3_low"
PAUSES = {
    "background_generation_paused",
    "offline_cache_miss",
    "another_writer_is_active",
    "background_yielded_to_user",
    "semantic_attempt_limit",
    "gateway_budget_margin_exhausted",
    "gateway_balance_unavailable",
    "gateway_not_configured",
    "gateway_http_error",
    "waiting_for_event_corpus",
    "deadline_or_cancellation",
}
# event-discovery/4. Every match is stored (it is free). Paid background
# Semantic runs only where the background can deliver a card: companies with an
# active feed. Specific matches are queued for them; an economy-wide match only
# while the company's macro slot is open and no other macro pair is waiting.
# Other companies are served by their own feed request, which picks from the
# stored matches and queues their pairs when the feed becomes active.
PROMOTE_PER_REQUEST = 10
MACRO_QUOTA_DAYS = 7
ACTIVE_DAYS = 7


def discovery_mode(conn):
    version = os.getenv("ML_DISCOVERY_VERSION", event_discovery.VERSION)
    model_mode = os.getenv("ML_DISCOVERY_LLM_MODE", "")
    if model_mode not in {"", "low_20k"} or (model_mode and version != PILOT_VERSION):
        raise ValueError("invalid_discovery_llm_mode")
    if version in (VERSION, event_discovery.VERSION):
        return False, set()
    if version != PILOT_VERSION:
        raise ValueError("invalid_discovery_version")
    expected_database = FULL_PILOT_DATABASE if model_mode else PILOT_DATABASE
    if conn.info.dbname != expected_database:
        raise ValueError("discovery_v3_requires_pilot_database")
    if corpus_events.mode() != "corpus_first" or os.getenv("ML_CORPUS_DATABASE_URL"):
        raise ValueError("discovery_v3_requires_local_corpus")
    routes = set(os.getenv("ML_DISCOVERY_ROUTES", "high").split(","))
    if not routes or routes - {"high", "review"}:
        raise ValueError("invalid_discovery_pilot_routes")
    return True, routes


def register_pilot_pairs(conn, news_id, news, events, routes):
    from ml.eval.discovery_v3.rules import score_event

    active = conn.execute("""SELECT DISTINCT company_id FROM ml_feed_contexts
        WHERE last_requested>now()-interval '7 days' ORDER BY company_id""").fetchall()
    portfolio = profiles()
    for row in active:
        uid = row["company_id"]
        if uid not in portfolio:
            continue
        profile = portfolio[uid]
        selected = []
        for event in events:
            if event["status"] == "insufficient_data":
                continue
            result = score_event(news, event, profile)
            if result["route"] in routes:
                selected.append(
                    {
                        **result,
                        "event_id": event["event_id"],
                        "event_fingerprint": fingerprint(event),
                    }
                )
        if selected:
            rank = max(1000 * (x["route"] == "high") + x["score"] for x in selected)
            conn.execute(
                """INSERT INTO ml_common_pairs
                (news_id,version,company_id,profile_hash,priority,reasons)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (
                    news_id,
                    PILOT_VERSION,
                    uid,
                    fingerprint(profile),
                    rank,
                    Jsonb(selected),
                ),
            )


def pilot_events(events, evidence, routes):
    selected = {
        row["event_id"]: row["event_fingerprint"]
        for row in evidence
        if row.get("discovery_version") == PILOT_VERSION and row.get("route") in routes
    }
    return [
        event
        for event in events
        if selected.get(event["event_id"]) == fingerprint(event)
    ]


def ensure(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_common_news (
        news_id bigint NOT NULL REFERENCES news_input_versions(id), version text NOT NULL,
        source_hash text NOT NULL, status text NOT NULL DEFAULT 'pending',
        artifact jsonb, artifact_hash text, error text,
        next_attempt timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(news_id,version))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_common_pairs (
        news_id bigint NOT NULL REFERENCES news_input_versions(id), version text NOT NULL,
        company_id text NOT NULL, profile_hash text NOT NULL, priority integer NOT NULL,
        reasons jsonb NOT NULL, status text NOT NULL DEFAULT 'pending',
        artifact jsonb, artifact_hash text, error text,
        next_attempt timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(news_id,version,company_id,profile_hash))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_common_scopes (
        news_id bigint NOT NULL REFERENCES news_input_versions(id), version text NOT NULL,
        status text NOT NULL DEFAULT 'pending', artifact jsonb, artifact_hash text, error text,
        next_attempt timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(news_id,version))""")
    conn.execute(
        "ALTER TABLE IF EXISTS ml_feed_contexts ADD COLUMN IF NOT EXISTS last_visited timestamptz"
    )
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_event_matches (
        news_id bigint NOT NULL REFERENCES news_input_versions(id), version text NOT NULL,
        company_id text NOT NULL, profile_hash text NOT NULL, event_id text NOT NULL,
        event_fingerprint text NOT NULL, macro boolean NOT NULL, primary_channel text NOT NULL,
        priority integer NOT NULL, match jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(news_id,version,company_id,profile_hash,event_id))""")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ml_event_matches_company ON ml_event_matches(company_id,profile_hash,version)"
    )
    conn.execute(
        "ALTER TABLE ml_common_scopes ADD COLUMN IF NOT EXISTS portfolio_hash text"
    )
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_job_reruns (
        job_id bigint NOT NULL, pair_artifact_hash text NOT NULL,
        previous_outcome text NOT NULL, rerun_at timestamptz NOT NULL DEFAULT now(),
        PRIMARY KEY(job_id,pair_artifact_hash))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ml_feed_selections (
        job_id bigint PRIMARY KEY, company_id text NOT NULL, role text NOT NULL,
        news_id bigint NOT NULL, macro boolean NOT NULL, origin text NOT NULL,
        selected_at timestamptz NOT NULL DEFAULT now())""")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ml_feed_selections_quota ON ml_feed_selections(company_id,role,macro,selected_at)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ml_common_news_queue ON ml_common_news(version,status,next_attempt)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS ml_common_pairs_queue ON ml_common_pairs(version,status,next_attempt)"
    )


def eligible(news):
    return (
        not news.date_guessed
        and news.text_origin in ("article", "feed_content")
        and len(news.body) >= 200
    )


LABOUR_TITLE = r"рын\w* труда|дефицит\w* кадр|\bмрот|оплат\w* труда|трудов\w* мигрант"
FINANCING_TITLE = r"ставк|ruonia|кредит|лизинг|заем|займ|облигац"
MACRO_REASONS = {"financing_research", "employer_research"}


def priority(profile, news, reasons):
    """Legacy text shortlist order, used only before events are prepared.

    An industry word in the title is the strongest signal. Rate and wage news
    count only when the title is about them (a word deep in the body is noise),
    and never outrank an industry title: event-discovery/4 and the macro quota
    decide what reaches a feed, not this order.
    """
    title = news.title
    score = 0
    for reason in reasons:
        if reason.startswith("subject_activity:"):
            name = reason.split(":", 1)[1]
            pattern = SUBJECTS.get(name, r"\b(?:рыб\w*|fish\w*)")
            score += 6 if re.search(pattern, title, re.IGNORECASE) else 1
    if "financing_research" in reasons and re.search(
        FINANCING_TITLE, title, re.IGNORECASE
    ):
        score += 2
    if "employer_research" in reasons and re.search(LABOUR_TITLE, title, re.IGNORECASE):
        score += 2
    if "trade_country_research" in reasons:
        score += 1
    return score


def is_macro(reasons):
    """A legacy shortlist made only of economy-wide channels."""
    return bool(reasons) and set(reasons) <= MACRO_REASONS


def foreign_macro(news, reasons):
    """Macro-only news about another country's rate or wages: no channel here."""
    return (
        is_macro(reasons)
        and bool(event_discovery.FOREIGN.search(news.title))
        and not event_discovery.DOMESTIC.search(news.title)
    )


def shortlist(profile, news):
    reasons = discover(profile, news, version="fulltext-discovery/2")
    return reasons, priority(profile, news, reasons)


def register_news(conn, limit=10):
    """Bounded local fanout across all 115 profiles, with no model calls."""
    pilot, _ = discovery_mode(conn)
    version = PILOT_VERSION if pilot else VERSION
    rows = conn.execute(
        """SELECT n.id,n.payload FROM current_news_inputs n
        LEFT JOIN ml_common_news c ON c.news_id=n.id AND c.version=%s
        WHERE c.news_id IS NULL
        ORDER BY n.id DESC LIMIT %s""",
        (version, limit),
    ).fetchall()
    for row in rows:
        try:
            news = News.model_validate(row["payload"])
        except ValidationError as exc:
            conn.execute(
                """INSERT INTO ml_common_news(news_id,version,source_hash,status,error)
                VALUES(%s,%s,%s,'ineligible',%s) ON CONFLICT DO NOTHING""",
                (
                    row["id"],
                    version,
                    fingerprint(row["payload"]),
                    exc.errors(include_input=False)[0]["type"],
                ),
            )
            continue
        good = pilot or (
            eligible(news) and fingerprint(news.model_dump()) not in failed_sources()
        )
        conn.execute(
            """INSERT INTO ml_common_news(news_id,version,source_hash,status)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (
                row["id"],
                version,
                fingerprint(news.model_dump()),
                "pending" if good else "ineligible",
            ),
        )
        if not good or pilot or event_discovery.enabled():
            # event-discovery/4 registers pairs after events and their scope.
            continue
        for uid, profile in profiles().items():
            reasons, priority = shortlist(profile, news)
            if reasons:
                conn.execute(
                    """INSERT INTO ml_common_pairs
                    (news_id,version,company_id,profile_hash,priority,reasons)
                    VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    (
                        row["id"],
                        version,
                        uid,
                        fingerprint(profile),
                        priority,
                        Jsonb(reasons),
                    ),
                )
    return len(rows)


ACTIVE_CONTEXT = (
    "greatest(f.last_requested, coalesce(f.last_visited, f.last_requested))"
    f" > now() - make_interval(days => {ACTIVE_DAYS})"
)


def active_companies(conn):
    return {
        row["company_id"]
        for row in conn.execute(
            f"SELECT DISTINCT company_id FROM ml_feed_contexts f WHERE {ACTIVE_CONTEXT}"
        )
    }


def _summary(match):
    return {
        key: match[key]
        for key in ("event_id", "event_fingerprint", "primary", "macro", "priority")
    }


def pair_reasons(summaries):
    """Queue row for one company and news: its matched events, specific first."""
    events = sorted(summaries, key=lambda e: (e["macro"], -e["priority"]))
    top = events[0]
    return (
        top["macro"],
        top["priority"],
        {
            "discovery_version": event_discovery.VERSION,
            "macro": top["macro"],
            "primary": top["primary"],
            "events": events,
        },
    )


def queue_pair(conn, news_id, uid, profile_hash, summaries):
    _, rank, reasons = pair_reasons(summaries)
    conn.execute(
        """INSERT INTO ml_common_pairs
        (news_id,version,company_id,profile_hash,priority,reasons)
        VALUES(%s,%s,%s,%s,%s,%s)
        ON CONFLICT (news_id,version,company_id,profile_hash) DO UPDATE SET
        priority=EXCLUDED.priority,reasons=EXCLUDED.reasons,status='pending',
        artifact=NULL,artifact_hash=NULL,error=NULL,next_attempt=now(),updated_at=now()
        WHERE jsonb_typeof(ml_common_pairs.reasons)<>'object'""",
        (news_id, VERSION, uid, profile_hash, rank, Jsonb(reasons)),
    )


def macro_slot_open(conn, uid):
    """A macro pair is worth paid Semantic for this company right now."""
    return conn.execute(
        f"""SELECT EXISTS (SELECT 1 FROM ml_feed_contexts f
            WHERE f.company_id=%s AND {ACTIVE_CONTEXT}
            AND NOT {macro_taken_sql("f.company_id", "f.role")})
        AND NOT EXISTS (SELECT 1 FROM ml_common_pairs p
            WHERE p.company_id=%s AND p.version=%s AND jsonb_typeof(p.reasons)='object'
            AND (p.reasons->>'macro')::boolean
            AND (p.status IN ('pending','waiting_budget') OR (p.status='ready'
              AND coalesce((p.reasons->>'used_macro')::boolean, true)
              AND p.updated_at>now()-make_interval(days=>{MACRO_QUOTA_DAYS})
              AND NOT EXISTS (SELECT 1 FROM recommendation_jobs j
                WHERE j.news_input_version_id=p.news_id AND j.company_id=p.company_id))))
        AS open""",
        (uid, uid, VERSION),
    ).fetchone()["open"]


def register_matches(conn, news_id, news, events, records):
    """Store every event-discovery/4 match of a news; queue paid work for active feeds."""
    portfolio = profiles()
    hashes = {uid: fingerprint(p) for uid, p in portfolio.items()}
    by_event = {record["event_id"]: record for record in records}
    conn.execute(
        "DELETE FROM ml_event_matches WHERE news_id=%s AND version=%s",
        (news_id, VERSION),
    )
    per_company = {}
    for event in events:
        if event["status"] == "insufficient_data":
            continue
        found = event_discovery.match_event(
            news.id, event, by_event.get(event["event_id"]), portfolio
        )
        for uid, match in found.items():
            conn.execute(
                """INSERT INTO ml_event_matches(news_id,version,company_id,profile_hash,
                event_id,event_fingerprint,macro,primary_channel,priority,match)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    news_id,
                    VERSION,
                    uid,
                    hashes[uid],
                    match["event_id"],
                    match["event_fingerprint"],
                    match["macro"],
                    match["primary"],
                    match["priority"],
                    Jsonb(match),
                ),
            )
            per_company.setdefault(uid, []).append(_summary(match))
    queued = 0
    for uid in sorted(active_companies(conn) & set(per_company)):
        macro, _, _ = pair_reasons(per_company[uid])
        if macro and not macro_slot_open(conn, uid):
            continue
        queue_pair(conn, news_id, uid, hashes[uid], per_company[uid])
        queued += 1
    return {"matched": len(per_company), "queued": queued}


def promote_for_company(conn, uid, limit=PROMOTE_PER_REQUEST):
    """Queue Semantic for a newly active company's stored matches.

    Specific matches first, by priority; at most one economy-wide match and
    only while the company's macro slot is open.
    """
    profile_hash = fingerprint(profiles()[uid])
    rows = conn.execute(
        """SELECT m.news_id,
        jsonb_agg(jsonb_build_object('event_id',m.event_id,'event_fingerprint',
          m.event_fingerprint,'primary',m.primary_channel,'macro',m.macro,
          'priority',m.priority)) AS events,
        bool_and(m.macro) AS macro, max(m.priority) AS best
        FROM ml_event_matches m
        JOIN current_news_inputs n ON n.id=m.news_id
        WHERE m.company_id=%s AND m.profile_hash=%s AND m.version=%s
        AND NOT EXISTS (SELECT 1 FROM ml_common_pairs p WHERE p.news_id=m.news_id
          AND p.version=m.version AND p.company_id=m.company_id
          AND p.profile_hash=m.profile_hash AND jsonb_typeof(p.reasons)='object')
        GROUP BY m.news_id ORDER BY bool_and(m.macro) ASC, max(m.priority) DESC,
        m.news_id DESC LIMIT %s""",
        (uid, profile_hash, VERSION, limit),
    ).fetchall()
    queued = 0
    for row in rows:
        if row["macro"] and not macro_slot_open(conn, uid):
            continue
        queue_pair(conn, row["news_id"], uid, profile_hash, row["events"])
        queued += 1
    return queued


def retire_legacy_pairs(conn):
    """Text-shortlist pairs waiting for Semantic are not spent under v4."""
    conn.execute(
        """UPDATE ml_common_pairs SET status='superseded',updated_at=now()
        WHERE version=%s AND status IN ('pending','waiting_budget')
        AND jsonb_typeof(reasons)<>'object'""",
        (VERSION,),
    )


def macro_taken_sql(company, role):
    """SQL condition: the context's economy-wide slot is taken.

    A slot is reserved while a job predicted as macro is queued or running.
    Only cards the user can see count (current_insights): a hidden older
    version of a news must not block its corrected version.
    After the job it counts only if a card was published and the channel its
    Semantic decision actually used is economy-wide (ml_payload.discovery.
    used_macro); a job without a published card releases the slot.
    """
    return f"""EXISTS (SELECT 1 FROM ml_feed_selections s
        JOIN recommendation_jobs j ON j.id=s.job_id
        WHERE s.company_id={company} AND s.role={role}
        AND s.selected_at>now()-make_interval(days=>{MACRO_QUOTA_DAYS})
        AND ((s.macro AND j.status IN ('queued','running'))
          OR EXISTS (SELECT 1 FROM insight_candidates ic JOIN current_insights i
            ON i.news_version_id=j.news_input_version_id AND i.company_id=j.company_id
            AND i.role=j.role AND i.status='published'
            WHERE ic.job_id=j.id AND coalesce(
              (ic.payload #>> '{{ml_payload,discovery,used_macro}}')::boolean, s.macro))))"""


def macro_used(conn, company_id, role):
    return bool(
        conn.execute(
            "SELECT " + macro_taken_sql("%s", "%s") + " AS taken",
            (company_id, role),
        ).fetchone()["taken"]
    )


def lock_context(conn, company_id, role):
    """The same transaction lock request_feed takes for a feed context."""
    conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
        (company_id + ":" + role,),
    )


RERUNNABLE = """SELECT j.id AS job_id,j.news_input_version_id AS news_id,j.company_id,j.role,
    coalesce(j.outcome,'failed:'||coalesce(j.last_error,'unknown')) AS outcome,
    p.artifact_hash,p.priority,
    coalesce((p.reasons->>'used_macro')::boolean,(p.reasons->>'macro')::boolean) AS macro
    FROM recommendation_jobs j
    JOIN company_profile_versions pv ON pv.id=j.company_profile_version_id
    JOIN ml_common_pairs p ON p.news_id=j.news_input_version_id AND p.version=%s
      AND p.company_id=j.company_id AND p.profile_hash=pv.input_hash
      AND jsonb_typeof(p.reasons)='object' AND p.status='ready'
    WHERE j.pipeline_version='fulltext-role-alfa/2'
    AND ((j.status='completed' AND j.outcome IN ('not_relevant','insufficient_data'))
      OR j.status='failed')
    AND j.finished_at<p.updated_at
    AND NOT EXISTS (SELECT 1 FROM insight_candidates c WHERE c.job_id=j.id)
    AND NOT EXISTS (SELECT 1 FROM ml_job_reruns r
      WHERE r.job_id=j.id AND r.pair_artifact_hash=p.artifact_hash)"""


def rerunnable_jobs(conn, company_id, role):
    """Refusals and failures whose pair event-discovery/4 confirmed afterwards.

    A failure includes a lease that expired before the model was called. A
    rerun cannot pay twice for an uncertain request: the inference layer
    refuses to resend it (paid_attempt_requires_reconciliation).

    A job keyed by (news version, profile version, role, pipeline) can exist only
    once, so a refusal from before the confirmation would block the news for
    this feed forever. Each refusal is rerun at most once per confirmed pair
    artifact; a refusal after the confirmation is final.
    """
    return {
        row["news_id"]: row
        for row in conn.execute(
            RERUNNABLE + " AND j.company_id=%s AND j.role=%s",
            (VERSION, company_id, role),
        )
    }


def requeue(conn, row):
    conn.execute(
        """INSERT INTO ml_job_reruns(job_id,pair_artifact_hash,previous_outcome)
        VALUES(%s,%s,%s)""",
        (row["job_id"], row["artifact_hash"], row["outcome"]),
    )
    conn.execute(
        """UPDATE recommendation_jobs SET status='queued',outcome=NULL,attempts=0,
        started_at=NULL,finished_at=NULL,last_error=NULL,lease_token=NULL,
        lease_expires_at=NULL,available_at=now()
        WHERE id=%s AND status IN ('completed','failed')""",
        (row["job_id"],),
    )
    return row["job_id"]


def requeue_confirmed(conn, limit=2):
    """Background counterpart of rerunnable_jobs for active feeds, quota first."""
    from ml.mvp_integration.live_policy import background_open

    if (
        not background_open()
        or conn.execute(
            "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running') LIMIT 1"
        ).fetchone()
    ):
        return []
    rows = conn.execute(
        f"""SELECT r.* FROM ({RERUNNABLE}) r JOIN ml_feed_contexts f
        ON f.company_id=r.company_id AND f.role=r.role WHERE {ACTIVE_CONTEXT}
        ORDER BY r.macro ASC,r.priority DESC LIMIT %s""",
        (VERSION, limit * 4),
    ).fetchall()
    jobs = []
    for row in rows:
        if len(jobs) >= limit:
            break
        lock_context(conn, row["company_id"], row["role"])
        if row["macro"] and macro_used(conn, row["company_id"], row["role"]):
            continue
        job = requeue(conn, row)
        record_selection(
            conn,
            job,
            row["company_id"],
            row["role"],
            row["news_id"],
            row["macro"],
            "background",
        )
        jobs.append(job)
    return jobs


def record_selection(conn, job_id, company_id, role, news_id, macro, origin):
    # A rerun job is selected again: its new run is the one the quota counts.
    conn.execute(
        """INSERT INTO ml_feed_selections(job_id,company_id,role,news_id,macro,origin)
        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(job_id) DO UPDATE SET
        macro=excluded.macro,origin=excluded.origin,selected_at=now()""",
        (job_id, company_id, role, news_id, macro, origin),
    )


def pack(data, receipts, source=None):
    packed = {"data": data, "receipts": receipts}
    if source:
        packed["source"] = source
    return packed


def unpack(row):
    saved = row["artifact"]
    if not saved or fingerprint(saved) != row["artifact_hash"]:
        raise ValueError("common_artifact_integrity_error")
    verify_receipts(saved["receipts"])
    return saved


def attach(inference, receipts):
    """Reused computation incurs zero NEW calls; original spend stays in artifact."""
    seen = {r["request_fingerprint"] for r in inference.receipts}
    for receipt in receipts:
        if receipt["request_fingerprint"] not in seen:
            inference.receipts.append({**receipt, "cache_hit": True})
            seen.add(receipt["request_fingerprint"])


def replay_events(saved, news, inference):
    if saved.get("source") == corpus_events.SOURCE:
        # Corpus events carry no extraction receipts: re-verify quotes and offsets
        # against this exact news text and restore canonical key order instead.
        return corpus_events.canonical(saved["data"], news), []
    # JSONB reorders keys. Semantic prompts embed JSON as a string, so equal
    # mappings with a different insertion order would silently miss paid caches.
    # Restore canonical extraction order using the original exact cached calls.
    replay = Inference(inference.context, live=False, storage=inference.storage)
    try:
        events = extract(news, replay, prepared=True)
    finally:
        replay.close()
    if events != saved["data"]:
        raise ValueError("common_artifact_integrity_error")
    return events, replay.receipts


class PreparedMixin:
    """Consumption adapter; exact version/context only, never approximate matches."""

    def prepared_events(self, news):
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            pilot, _ = discovery_mode(conn)
            if not conn.execute("SELECT to_regclass('ml_common_news') AS t").fetchone()[
                "t"
            ]:
                return [] if pilot else None
            row = conn.execute(
                """SELECT c.* FROM ml_common_news c JOIN news_input_versions n ON n.id=c.news_id
                WHERE c.version=%s AND c.source_hash=%s AND c.status='ready' ORDER BY c.news_id DESC LIMIT 1""",
                (PILOT_VERSION if pilot else VERSION, fingerprint(news.model_dump())),
            ).fetchone()
        if not row:
            return [] if pilot else None
        saved = unpack(row)
        # Replay verified cached extraction to bind every quotation and offset to
        # this exact source and current preparation implementation, without API.
        events, receipts = replay_events(saved, news, self)
        attach(self, receipts)
        return events

    def prepared_assessment(self, item, event, observed, match=None):
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            pilot, routes = discovery_mode(conn)
            if not conn.execute(
                "SELECT to_regclass('ml_common_pairs') AS t"
            ).fetchone()["t"]:
                return (None, None, []) if pilot else None
            row = conn.execute(
                """SELECT * FROM ml_common_pairs WHERE news_id=%s AND version=%s
                AND company_id=%s AND profile_hash=%s AND status IN ('ready','rejected')""",
                (
                    item.news_input_version_id,
                    PILOT_VERSION if pilot else VERSION,
                    item.company_id,
                    fingerprint(item.company_profile),
                ),
            ).fetchone()
        if not row or (pilot and not pilot_events([event], row["reasons"], routes)):
            # The consuming loop treats None as permission to assess live.
            return (None, None, []) if pilot else None
        saved = unpack(row)
        for entry in saved["data"]:
            trace = entry["trace"]
            canonical_context = semantic_context(item, event, observed, match)
            if trace["context"] != canonical_context:
                continue
            if (
                fingerprint(trace["identity"]) != trace["cache_key"]
                or fingerprint(trace["raw_response"]) != trace["raw_fingerprint"]
                or not any(
                    r["request_fingerprint"]
                    == fingerprint(trace["identity"]["request"])
                    and r["response_hash"] == trace["raw_fingerprint"]
                    for r in saved["receipts"]
                )
            ):
                raise ValueError("common_artifact_integrity_error")
            # Rebuild validation, rather than trust a stored accepted decision.
            validated = validate_semantic(trace["raw_response"], trace["context"])
            if validated != entry["validation"]:
                raise ValueError("common_artifact_integrity_error")
            attach(self, saved["receipts"])
            trace = {
                **trace,
                "context": canonical_context,
                "identity": {**trace["identity"], "context": canonical_context},
            }
            return validated, trace, entry["errors"]
        return (None, None, []) if pilot else None


def _finish(conn, table, keys, status, inference, data=None, error=None, source=None):
    artifact = pack(data, inference.receipts, source) if data is not None else None
    where = " AND ".join(k + "=%s" for k in keys)
    delay = datetime.now(UTC) + timedelta(minutes=15)
    conn.execute(
        f"""UPDATE {table} SET status=%s,artifact=%s,artifact_hash=%s,
        error=%s,next_attempt=%s,updated_at=now() WHERE {where}""",
        (
            status,
            Jsonb(artifact) if artifact else None,
            fingerprint(artifact) if artifact else None,
            error,
            delay,
            *keys.values(),
        ),
    )
    conn.commit()


def _scope_row(conn, version):
    if not event_discovery.enabled():
        return None
    return conn.execute(
        """SELECT c.news_id,c.artifact,c.artifact_hash,n.payload,
        s.status AS scope_status FROM ml_common_news c
        JOIN current_news_inputs n ON n.id=c.news_id
        LEFT JOIN ml_common_scopes s ON s.news_id=c.news_id AND s.version=c.version
        WHERE c.version=%s AND c.status='ready' AND (s.news_id IS NULL OR
          (s.status IN ('pending','waiting_budget') AND s.next_attempt<=now()))
        ORDER BY c.news_id DESC LIMIT 1""",
        (version,),
    ).fetchone()


def _pair_row(conn, version):
    v4 = event_discovery.enabled()
    return conn.execute(
        """SELECT p.*,n.payload,c.artifact AS news_artifact,c.artifact_hash AS news_artifact_hash
        FROM ml_common_pairs p JOIN ml_common_news c ON c.news_id=p.news_id AND c.version=p.version
        JOIN current_news_inputs n ON n.id=p.news_id
        WHERE p.version=%s AND c.status='ready' AND p.status IN ('pending','waiting_budget') AND p.next_attempt<=now()
        AND p.profile_hash=(%s::jsonb ->> p.company_id)
        AND (NOT %s OR jsonb_typeof(p.reasons)='object')
        ORDER BY EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=p.news_id
          AND j.company_id=p.company_id AND j.status='completed' AND j.pipeline_version='fulltext-role-alfa/2') DESC,
        EXISTS (SELECT 1 FROM ml_feed_contexts f WHERE f.company_id=p.company_id) DESC,
        (jsonb_typeof(p.reasons)='object' AND (p.reasons->>'macro')::boolean) ASC,
        p.priority DESC,p.news_id DESC LIMIT 1""",
        (version, Jsonb({uid: fingerprint(p) for uid, p in profiles().items()}), v4),
    ).fetchone()


def _scope_stage(conn, row, keys, inference):
    """One model call per event of a prepared news, then deterministic fan-out."""
    news = News.model_validate(row["payload"])
    saved = unpack({"artifact": row["artifact"], "artifact_hash": row["artifact_hash"]})
    events, _ = replay_events(saved, news, inference)
    conn.execute(
        """INSERT INTO ml_common_scopes(news_id,version) VALUES(%s,%s)
        ON CONFLICT DO NOTHING""",
        (keys["news_id"], keys["version"]),
    )
    records = [
        event_scope(news, event, inference)
        for event in events
        if event["status"] != "insufficient_data"
    ]
    register_matches(conn, keys["news_id"], news, events, records)
    conn.execute(
        "UPDATE ml_common_scopes SET portfolio_hash=%s WHERE news_id=%s AND version=%s",
        (portfolio_hash(), keys["news_id"], keys["version"]),
    )
    # An incomplete scope (timeout, unknown spend) is kept apart from "no
    # channel": the feed keeps offering the news and the operator sees it.
    complete = all(r["status"] in SCOPE_COMPLETE for r in records)
    status = "ready" if complete else "incomplete"
    _finish(conn, "ml_common_scopes", keys, status, inference, records)


def portfolio_hash():
    """Identity of the profiles the stored matches were computed against."""
    return fingerprint({uid: fingerprint(p) for uid, p in profiles().items()})


def rematch_stale(conn, limit=5):
    """Recompute matches of scoped news after a profile update, without model calls.

    Matches and pairs are keyed by the full profile fingerprint, so any profile
    change (even a dot in an OKVED name) made every stored match invisible to
    the new profile while the scope still read as done. Stored scope records and
    cached events are replayed; nothing is sent to the model.
    """
    from radar_ai.workers.processing import ProcessorContext

    from ml.fulltext_recommendations.inference import Inference

    current = portfolio_hash()
    rows = conn.execute(
        """SELECT s.news_id,s.version,s.artifact,s.artifact_hash,n.payload,
        c.artifact AS news_artifact,c.artifact_hash AS news_artifact_hash
        FROM ml_common_scopes s JOIN ml_common_news c USING(news_id,version)
        JOIN current_news_inputs n ON n.id=s.news_id
        WHERE s.version=%s AND s.status IN ('ready','incomplete') AND c.status='ready'
        AND s.portfolio_hash IS DISTINCT FROM %s
        AND s.portfolio_hash IS DISTINCT FROM 'failed:'||%s
        ORDER BY s.news_id DESC LIMIT %s""",
        (VERSION, current, current, limit),
    ).fetchall()
    done = 0
    for row in rows:
        context = ProcessorContext(deadline=time.monotonic() + 60, cancelled=Event())
        replay = Inference(context, live=False)
        try:
            news = News.model_validate(row["payload"])
            records = unpack(row)["data"]
            saved = unpack(
                {
                    "artifact": row["news_artifact"],
                    "artifact_hash": row["news_artifact_hash"],
                }
            )
            events, _ = replay_events(saved, news, replay)
            register_matches(conn, row["news_id"], news, events, records)
            mark = current
            done += 1
        except (ValueError, OSError):
            conn.rollback()
            mark = "failed:" + current
        finally:
            replay.close()
        conn.execute(
            "UPDATE ml_common_scopes SET portfolio_hash=%s WHERE news_id=%s AND version=%s",
            (mark, row["news_id"], row["version"]),
        )
        conn.commit()
    return done


def _v4_events(news, events, reasons, profile, inference):
    """Events of the pair registered by event-discovery/4, with their matches."""
    wanted = {
        e["event_id"]: e["event_fingerprint"]
        for e in reasons["events"]
        if reasons["macro"] or not e["macro"]
    }
    selected = []
    for event in events:
        if wanted.get(event["event_id"]) != fingerprint(event):
            continue
        record = event_scope(news, event, inference)
        match = event_discovery.match_pair(news.id, event, record, profile, profiles())
        if match:
            selected.append((event, match))
    return sorted(selected, key=lambda pair: -pair[1]["priority"])


def prepare_one(conn, stop, *, live=True):
    """One shared stage per tick, only while the personal queue is idle."""
    from ml.mvp_integration.bounded_inference import BoundedInference

    pilot, routes = discovery_mode(conn)
    version = PILOT_VERSION if pilot else VERSION
    if conn.execute(
        "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running') LIMIT 1"
    ).fetchone():
        return
    # Prefer extraction needed by active contexts, then freshest news.
    extraction_row = conn.execute(
        """SELECT c.*,n.payload FROM ml_common_news c
        JOIN current_news_inputs n ON n.id=c.news_id
        WHERE c.version=%s AND c.status IN ('pending','waiting_budget') AND c.next_attempt<=now()
        ORDER BY EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=c.news_id
          AND j.status='completed' AND j.pipeline_version='fulltext-role-alfa/2') DESC,
        EXISTS (SELECT 1 FROM ml_common_pairs p JOIN ml_feed_contexts f
          ON f.company_id=p.company_id WHERE p.news_id=c.news_id) DESC,c.news_id DESC LIMIT 1""",
        (version,),
    ).fetchone()
    # Rotate stages so ingestion, scoping and matching cannot starve each other.
    stages = [
        ("ml_common_news", lambda: extraction_row),
        ("ml_common_scopes", lambda: None if pilot else _scope_row(conn, version)),
        ("ml_common_pairs", lambda: _pair_row(conn, version)),
    ]
    turn = int(time.monotonic()) % len(stages)
    table, row = None, None
    for name, fetch in stages[turn:] + stages[:turn]:
        if found := fetch():
            table, row = name, found
            break
    if not row:
        return
    keys = {"news_id": row["news_id"], "version": version}
    if table == "ml_common_pairs":
        keys.update(company_id=row["company_id"], profile_hash=row["profile_hash"])
    from radar_ai.workers.processing import ProcessorContext

    context = ProcessorContext(deadline=time.monotonic() + 600, cancelled=stop)
    inference = BoundedInference(context, allowed=live, background=True)
    inference.common_stage = True
    try:
        news = News.model_validate(row["payload"])
        if table == "ml_common_scopes":
            _scope_stage(conn, row, keys, inference)
            return
        if table == "ml_common_news":
            if row["source_hash"] != fingerprint(news.model_dump()):
                raise ValueError("source_hash_mismatch")
            if corpus_events.mode() == "corpus_first":
                outcome, found = corpus_events.lookup(
                    conn, row["news_id"], news, since=row.get("created_at")
                )
                if outcome == "events":
                    if pilot:
                        register_pilot_pairs(conn, row["news_id"], news, found, routes)
                    _finish(
                        conn,
                        table,
                        keys,
                        "ready",
                        inference,
                        found,
                        source=corpus_events.SOURCE,
                    )
                    return
                if outcome == "wait":
                    raise ValueError("waiting_for_event_corpus")
            if pilot:
                _finish(
                    conn,
                    table,
                    keys,
                    "insufficient",
                    inference,
                    error="pilot_no_verified_corpus",
                )
                return
            data = extract(news, inference, prepared=True)
            status = (
                "ready"
                if any(e["status"] != "insufficient_data" for e in data)
                else "insufficient"
            )
        else:
            saved = unpack(
                {
                    "artifact": row["news_artifact"],
                    "artifact_hash": row["news_artifact_hash"],
                }
            )
            profile = profiles()[row["company_id"]]
            item = SimpleNamespace(
                company_id=row["company_id"],
                news=news,
                company_profile=profile,
                pipeline_version="fulltext-role-alfa/2",
            )
            data = []
            events, _ = replay_events(saved, news, inference)
            v4 = isinstance(row["reasons"], dict)
            if v4:
                pairs = _v4_events(news, events, row["reasons"], profile, inference)
            else:
                if pilot:
                    events = pilot_events(events, row["reasons"], routes)
                pairs = [(event, None) for event in events]
            failed_events = []
            accepted_matches = []
            for event, match in pairs:
                if event["status"] == "insufficient_data":
                    continue
                try:
                    validation, trace, errors = assess_event(
                        item, event, features(profile), inference, match
                    )
                    if validation is None:
                        raise ValueError("semantic_validation_failed")
                except (ValueError, OSError) as exc:
                    if not pilot or str(exc) in PAUSES:
                        raise
                    failed_events.append(event["event_id"])
                    continue
                data.append(
                    {"validation": validation, "trace": trace, "errors": errors}
                )
                result = validation["result"]
                if match and result["decision"] in ("direct", "supported_conditional"):
                    accepted_matches.append(
                        (
                            match,
                            result["company_feature_refs"],
                            result["event_evidence_refs"],
                        )
                    )
            status = (
                "ready"
                if any(
                    x["validation"]["result"]["decision"]
                    in ("direct", "supported_conditional")
                    for x in data
                )
                else "rejected"
            )
            if v4 and accepted_matches:
                # The best accepted event decides how the pair counts for the
                # macro quota: by the channel Semantic used, not the prediction.
                match, refs, facts = accepted_matches[0]
                channel = event_discovery.used_channel(match, refs, facts)
                used = channel is None or event_discovery.channel_is_macro(
                    match, channel
                )
                conn.execute(
                    """UPDATE ml_common_pairs SET reasons=reasons||%s
                    WHERE news_id=%s AND version=%s AND company_id=%s AND profile_hash=%s""",
                    (
                        Jsonb({"used_macro": used}),
                        keys["news_id"],
                        keys["version"],
                        keys["company_id"],
                        keys["profile_hash"],
                    ),
                )
            if pilot and (failed_events or not events):
                if status != "ready":
                    status = "failed"
                _finish(
                    conn,
                    table,
                    keys,
                    status,
                    inference,
                    data,
                    error="stage_failed_requires_review",
                )
                return
        _finish(conn, table, keys, status, inference, data)
    except (ValueError, OSError) as error:
        code = str(error)
        paused = code in PAUSES
        # Provider text/credentials never stored. Unknown spent remains failed.
        if table == "ml_common_scopes":
            conn.rollback()
            conn.execute(
                """INSERT INTO ml_common_scopes(news_id,version) VALUES(%s,%s)
                ON CONFLICT DO NOTHING""",
                (keys["news_id"], keys["version"]),
            )
        _finish(
            conn,
            table,
            keys,
            "waiting_budget" if paused else "failed",
            inference,
            error=code if paused else "stage_failed_requires_review",
        )
    finally:
        inference.close()


def enqueue_roles(conn, limit=2):
    """Best accepted pairs for recently active roles; never all 115 x 5 feeds.

    Under event-discovery/4 specific matches go first and a context gets at most
    one economy-wide card per MACRO_QUOTA_DAYS. The quota is applied inside the
    query, so blocked macro pairs cannot crowd out eligible ones.
    """
    from ml.mvp_integration.live_policy import background_open

    pilot, _ = discovery_mode(conn)
    if not background_open():
        return []
    if conn.execute(
        "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running') LIMIT 1"
    ).fetchone():
        return []
    v4 = not pilot and event_discovery.enabled()
    macro = (
        "(jsonb_typeof(p.reasons)='object' AND coalesce("
        "(p.reasons->>'used_macro')::boolean,(p.reasons->>'macro')::boolean))"
    )
    quota = (
        f"AND NOT ({macro} AND {macro_taken_sql('p.company_id', 'f.role')})"
        if v4
        else ""
    )
    rows = conn.execute(
        f"""SELECT p.*,n.payload,f.role,{macro} AS macro
        FROM ml_common_pairs p
        JOIN current_news_inputs n ON n.id=p.news_id
        JOIN ml_feed_contexts f ON f.company_id=p.company_id
        WHERE p.version=%s AND p.status='ready' AND {ACTIVE_CONTEXT}
        AND (NOT %s OR jsonb_typeof(p.reasons)='object') {quota}
        AND NOT EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=p.news_id
            AND j.company_id=p.company_id AND j.role=f.role AND j.pipeline_version='fulltext-role-alfa/2')
        ORDER BY f.last_requested DESC,{macro} ASC,p.priority DESC,p.news_id DESC
        LIMIT %s""",
        (PILOT_VERSION if pilot else VERSION, v4, limit * 4),
    ).fetchall()
    jobs = []
    for row in rows:
        if len(jobs) >= limit:
            break
        profile = profiles()[row["company_id"]]
        if fingerprint(profile) != row["profile_hash"]:
            continue
        if v4:
            # Serialize with request_feed for this context, then re-check: a
            # user request may have reserved the macro slot meanwhile.
            lock_context(conn, row["company_id"], row["role"])
        if v4 and row["macro"] and macro_used(conn, row["company_id"], row["role"]):
            continue
        job = submit(conn, row["payload"], profile, row["role"])
        conn.execute(
            "INSERT INTO ml_feed_job_origins(job_id,origin) VALUES(%s,'background') ON CONFLICT DO NOTHING",
            (job,),
        )
        if v4:
            record_selection(
                conn,
                job,
                row["company_id"],
                row["role"],
                row["news_id"],
                bool(row["macro"]),
                "background",
            )
        jobs.append(job)
    return jobs


def main():
    stop = Event()
    import signal

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        from ml.mvp_integration.feed_flow import ensure as feed_ensure

        pilot, _ = discovery_mode(conn)
        feed_ensure(conn)
        ensure(conn)
        if not pilot and event_discovery.enabled():
            retire_legacy_pairs(conn)
        conn.commit()
        while not stop.is_set():
            # Session lock serializes common workers across restarts/replicas.
            locked = conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended('ml-common-stage-worker',0)) AS ok"
            ).fetchone()["ok"]
            if locked:
                try:
                    if not pilot and corpus_events.mode() == "corpus_first":
                        corpus_events.import_news(conn)
                        conn.commit()
                    register_news(conn)
                    conn.commit()
                    if not pilot and event_discovery.enabled():
                        rematch_stale(conn)
                    prepare_one(conn, stop)
                    enqueue_roles(conn)
                    if not pilot and event_discovery.enabled():
                        requeue_confirmed(conn)
                    conn.commit()
                finally:
                    conn.execute(
                        "SELECT pg_advisory_unlock(hashtextextended('ml-common-stage-worker',0))"
                    )
                    conn.commit()
            stop.wait(3)


if __name__ == "__main__":
    main()
