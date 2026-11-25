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

from ml.fulltext_recommendations import (
    assess_event,
    discover,
    extract,
    features,
    semantic_context,
)
from ml.fulltext_recommendations.contracts import News
from ml.fulltext_recommendations.inference import Inference
from ml.mvp_integration import corpus_events
from ml.mvp_integration.feed_flow import failed_sources, profiles
from ml.mvp_integration.intake import submit
from ml.mvp_integration.trace_bridge import verify_receipts
from ml.semantic_feed_v1.context_binding import (
    validate_bound_result as validate_result_v2,
)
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
}


def discovery_mode(conn):
    version = os.getenv("ML_DISCOVERY_VERSION", VERSION)
    model_mode = os.getenv("ML_DISCOVERY_LLM_MODE", "")
    if model_mode not in {"", "low_20k"} or (model_mode and version != PILOT_VERSION):
        raise ValueError("invalid_discovery_llm_mode")
    if version == VERSION:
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
FX_TITLE = (
    r"курс\w* (?:доллар|евро|юан|рубл|валют)|доллар\w*|\bюан\w*|\bевро\b|валют\w*"
    r"|девальвац\w*|пошлин\w*|санкци\w*"
)


def priority(profile, news, reasons):
    """Order of the research shortlist only; these rules never declare relevance.

    Discovery matches the whole article, so an industry word deep in the body (food
    aid in a war report) used to outrank a key-rate decision for a borrower. A match
    in the title now weighs more than one in the body, and macro news counts only
    through the company's own exposure: bank loans/leasing for rates, foreign trade
    for FX and duties.
    """
    raw, title = profile["raw"], news.title
    score = 0
    for reason in reasons:
        if reason.startswith("subject_activity:"):
            name = reason.split(":", 1)[1]
            pattern = SUBJECTS.get(name, r"\b(?:рыб\w*|fish\w*)")
            score += 6 if re.search(pattern, title, re.IGNORECASE) else 2
    if "financing_research" in reasons:
        score += 5 if re.search(FINANCING_TITLE, title, re.IGNORECASE) else 1
    if "employer_research" in reasons:
        score += 5 if re.search(LABOUR_TITLE, title, re.IGNORECASE) else 0
    if "trade_country_research" in reasons:
        score += 1
    if raw.get("FTS_FLAG") in ("1", "1.0") and re.search(
        FX_TITLE, title, re.IGNORECASE
    ):
        score += 4
    return score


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
        if not good or pilot:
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

    def prepared_assessment(self, item, event, observed):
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
            canonical_context = semantic_context(item, event, observed)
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
            validated = validate_result_v2(trace["raw_response"], trace["context"])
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
    row = conn.execute(
        """SELECT c.*,n.payload FROM ml_common_news c
        JOIN current_news_inputs n ON n.id=c.news_id
        WHERE c.version=%s AND c.status IN ('pending','waiting_budget') AND c.next_attempt<=now()
        ORDER BY EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=c.news_id
          AND j.status='completed' AND j.pipeline_version='fulltext-role-alfa/2') DESC,
        EXISTS (SELECT 1 FROM ml_common_pairs p JOIN ml_feed_contexts f
          ON f.company_id=p.company_id WHERE p.news_id=c.news_id) DESC,c.news_id DESC LIMIT 1""",
        (version,),
    ).fetchone()
    extraction_row = row
    # Alternate stages so ingestion cannot starve prepared company matches.
    if int(time.monotonic()) % 2:
        row = None
    table = "ml_common_news"
    if not row:
        table = "ml_common_pairs"
        row = conn.execute(
            """SELECT p.*,n.payload,c.artifact AS news_artifact,c.artifact_hash AS news_artifact_hash
            FROM ml_common_pairs p JOIN ml_common_news c ON c.news_id=p.news_id AND c.version=p.version
            JOIN current_news_inputs n ON n.id=p.news_id
            WHERE p.version=%s AND c.status='ready' AND p.status IN ('pending','waiting_budget') AND p.next_attempt<=now()
            AND p.profile_hash=(%s::jsonb ->> p.company_id)
            ORDER BY EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=p.news_id
              AND j.company_id=p.company_id AND j.status='completed' AND j.pipeline_version='fulltext-role-alfa/2') DESC,
            EXISTS (SELECT 1 FROM ml_feed_contexts f WHERE f.company_id=p.company_id) DESC,
            p.priority DESC,p.news_id DESC LIMIT 1""",
            (version, Jsonb({uid: fingerprint(p) for uid, p in profiles().items()})),
        ).fetchone()
    if not row and extraction_row:
        row, table = extraction_row, "ml_common_news"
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
            if pilot:
                events = pilot_events(events, row["reasons"], routes)
            failed_events = []
            for event in events:
                if event["status"] == "insufficient_data":
                    continue
                try:
                    validation, trace, errors = assess_event(
                        item, event, features(profile), inference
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
            status = (
                "ready"
                if any(
                    x["validation"]["result"]["decision"]
                    in ("direct", "supported_conditional")
                    for x in data
                )
                else "rejected"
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
    """Best accepted pairs for recently active roles; never all 115 x 5 feeds."""
    from ml.mvp_integration.live_policy import background_open

    pilot, _ = discovery_mode(conn)
    if not background_open():
        return []
    if conn.execute(
        "SELECT 1 FROM recommendation_jobs WHERE status IN ('queued','running') LIMIT 1"
    ).fetchone():
        return []
    rows = conn.execute(
        """SELECT p.*,n.payload,f.role FROM ml_common_pairs p
        JOIN current_news_inputs n ON n.id=p.news_id
        JOIN ml_feed_contexts f ON f.company_id=p.company_id
        WHERE p.version=%s AND p.status='ready' AND f.last_requested>now()-interval '7 days'
        AND NOT EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=p.news_id
            AND j.company_id=p.company_id AND j.role=f.role AND j.pipeline_version='fulltext-role-alfa/2')
        ORDER BY f.last_requested DESC,p.priority DESC,p.news_id DESC LIMIT %s""",
        (PILOT_VERSION if pilot else VERSION, limit),
    ).fetchall()
    jobs = []
    for row in rows:
        profile = profiles()[row["company_id"]]
        if fingerprint(profile) != row["profile_hash"]:
            continue
        job = submit(conn, row["payload"], profile, row["role"])
        conn.execute(
            "INSERT INTO ml_feed_job_origins(job_id,origin) VALUES(%s,'background') ON CONFLICT DO NOTHING",
            (job,),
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
                    prepare_one(conn, stop)
                    enqueue_roles(conn)
                    conn.commit()
                finally:
                    conn.execute(
                        "SELECT pg_advisory_unlock(hashtextextended('ml-common-stage-worker',0))"
                    )
                    conn.commit()
            stop.wait(3)


if __name__ == "__main__":
    main()
