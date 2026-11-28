"""Authenticated admin review surface; every publication requires a click."""

import hashlib
import os
from datetime import UTC, datetime

import httpx
import psycopg
from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from ml.mvp_integration.budget import (
    BudgetRefreshBusy,
    gateway_budget,
    refresh_gateway_budget,
)
from ml.mvp_integration.presentation import present
from ml.mvp_integration.publisher import publish
from ml.mvp_integration.review import load_candidate
from ml.mvp_integration.scoring import ratings_for
from ml.semantic_feed_v1.semantic import fingerprint

router = APIRouter(prefix="/review")


def connect_user(authorization):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "session_required")
    token_hash = hashlib.sha256(authorization[7:].encode()).hexdigest()
    conn = psycopg.connect(
        os.environ["DATABASE_URL"], connect_timeout=3, row_factory=dict_row
    )
    try:
        conn.execute("SET LOCAL statement_timeout='5s'")
        user = conn.execute(
            """SELECT u.id,u.access_role,u.company_id,u.business_role FROM users u JOIN auth_sessions s ON s.user_id=u.id
            WHERE s.token_hash=%s AND s.expires_at>now() AND u.active""",
            (token_hash,),
        ).fetchone()
        if not user:
            raise HTTPException(401, "session_required")
    except (HTTPException, psycopg.Error):
        conn.close()
        raise
    return conn, user


def connect_admin(authorization):
    conn, user = connect_user(authorization)
    if user["access_role"] != "admin":
        conn.close()
        raise HTTPException(403, "admin_session_required")
    return conn, user["id"]


@router.get("/budget")
def budget_status(authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    conn.close()
    return JSONResponse(gateway_budget(), headers={"Cache-Control": "no-store"})


@router.post("/budget/refresh")
def budget_refresh(authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    conn.close()
    try:
        budget = refresh_gateway_budget()
    except BudgetRefreshBusy:
        raise HTTPException(429, "budget_refresh_cooldown") from None
    except (httpx.HTTPError, KeyError, OSError, ValueError):
        raise HTTPException(502, "budget_refresh_unavailable") from None
    return JSONResponse(budget, headers={"Cache-Control": "no-store"})


@router.get("/event-corpus")
def event_corpus(authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    with conn:
        if not conn.execute(
            "SELECT to_regclass('night_event_corpus.batch_runs') AS name"
        ).fetchone()["name"]:
            return {"batch": None}
        batch = conn.execute(
            """SELECT batch_id, pipeline, news_version_ids, report
               FROM night_event_corpus.batch_runs
               ORDER BY created_at DESC, batch_id DESC LIMIT 1"""
        ).fetchone()
        if batch is None:
            return {"batch": None}
        ids = batch["news_version_ids"]
        statuses = conn.execute(
            """SELECT status,count(*) AS n FROM night_event_corpus.jobs
               WHERE pipeline=%s AND news_version_id=ANY(%s) GROUP BY status""",
            (batch["pipeline"], ids),
        ).fetchall()
        events = conn.execute(
            """SELECT v.event_id AS id,v.payload->>'subject' AS subject,
                      v.payload->>'category' AS category,v.payload->>'modality' AS modality,
                      v.payload->>'event_date_text' AS event_date,
                      v.payload#>>'{facts,0,quote}' AS evidence,
                      array_agg(DISTINCT n.payload->>'url') AS sources
               FROM night_event_corpus.event_versions v
               JOIN night_event_corpus.source_refs r
                 ON (v.event_id,v.version)=(r.event_id,r.event_version)
               JOIN night_event_corpus.jobs j ON j.id=r.job_id
               JOIN public.news_input_versions n ON n.id=r.news_version_id
               WHERE j.pipeline=%s AND r.news_version_id=ANY(%s)
               GROUP BY v.event_id,v.version,v.payload
               ORDER BY v.event_id,v.version DESC""",
            (batch["pipeline"], ids),
        ).fetchall()
        return {
            "batch": batch["batch_id"],
            "publications": len(ids),
            "statuses": {row["status"]: row["n"] for row in statuses},
            "events": list({row["id"]: row for row in reversed(events)}.values()),
            "matching": batch["report"],
        }


@router.get("/status")
def publication_status(authorization: str | None = Header(default=None)):
    conn, user = connect_user(authorization)
    with conn:
        if user["access_role"] != "company_user":
            return {"published_events": 0, "processing": 0, "pending_review": 0}
        params = (user["company_id"], user["business_role"])
        published = conn.execute(
            "SELECT count(DISTINCT card#>>'{sources,0,id}') AS n FROM current_insights WHERE company_id=%s AND role=%s AND status='published'",
            params,
        ).fetchone()["n"]
        processing = conn.execute(
            "SELECT count(*) AS n FROM recommendation_jobs WHERE company_id=%s AND role=%s AND status IN ('queued','running')",
            params,
        ).fetchone()["n"]
        pending = conn.execute(
            "SELECT count(*) AS n FROM insight_candidates c JOIN recommendation_jobs j ON j.id=c.job_id JOIN current_news_inputs n ON n.id=j.news_input_version_id WHERE j.company_id=%s AND j.role=%s AND c.verification_status='review_required'",
            params,
        ).fetchone()["n"]
        from ml.mvp_integration.feed_flow import remaining
        from ml.mvp_integration.gateway import configured

        context = None
        has_contexts = conn.execute(
            "SELECT to_regclass('ml_feed_contexts') AS name"
        ).fetchone()["name"]
        if has_contexts:
            context = conn.execute(
                "SELECT job_ids FROM ml_feed_contexts WHERE company_id=%s AND role=%s",
                params,
            ).fetchone()
        counts = {
            r["status"]: r["n"]
            for r in conn.execute(
                "SELECT status,count(*) AS n FROM recommendation_jobs WHERE id=ANY(%s) GROUP BY status",
                (context["job_ids"] if context else [],),
            )
        }
        paused = conn.execute(
            "SELECT count(*) AS n FROM recommendation_jobs WHERE id=ANY(%s) AND last_error IN ('background_generation_paused','post_reset_generation_limit','semantic_attempt_limit')",
            (context["job_ids"] if context else [],),
        ).fetchone()["n"]
        return {
            "published_events": published,
            "processing": processing,
            "pending_review": pending,
            "last_requested_count": len(context["job_ids"]) if context else 0,
            "last_completed": counts.get("completed", 0),
            "last_failed": counts.get("failed", 0),
            "last_paused": paused,
            "budget_remaining_requests": remaining(),
            "llm_configured": configured(),
        }


class FeedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    manual: bool = False


@router.post("/feed/refresh")
def refresh_feed(body: FeedRequest, authorization: str | None = Header(default=None)):
    from ml.mvp_integration.feed_flow import request_feed

    conn, user = connect_user(authorization)
    with conn:
        if user["access_role"] != "company_user":
            raise HTTPException(403, "company_session_required")
        return request_feed(conn, user, manual=body.manual)


def preview(conn, candidate_id):
    row = conn.execute(
        "SELECT verification_status,created_at FROM insight_candidates WHERE id=%s",
        (candidate_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "candidate_not_found")
    candidate, item = load_candidate(conn, candidate_id)
    if row["verification_status"] == "approved":
        published = conn.execute(
            "SELECT i.card,r.receipt FROM ml_candidate_reviews r JOIN insights i ON i.id=r.insight_id WHERE r.candidate_id=%s",
            (candidate_id,),
        ).fetchone()
        if published is None:
            raise HTTPException(409, "publication_receipt_missing")
        card = published["card"]
        ratings = published["receipt"]["ratings"]
    else:
        ratings = ratings_for(candidate)
        card = present(candidate, item, ratings=ratings, created_at=row["created_at"])
    return {
        "candidate_id": candidate_id,
        "status": row["verification_status"],
        "candidate_hash": fingerprint(candidate),
        "card_hash": fingerprint(card),
        "card": card,
        "ratings": ratings,
        "disclosure": "В локальном демо включена автоматическая проверка и публикация по разрешению пользователя. Индекс релевантности рассчитывается по правилам; это не вероятность и не размер финансового эффекта.",
    }


@router.get("/published-cards")
def published_cards(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    authorization: str | None = Header(default=None),
):
    conn, _ = connect_admin(authorization)
    with conn:
        return conn.execute(
            """SELECT
              (SELECT count(*) FROM public.current_insights
                WHERE status='published') AS total,
              COALESCE(
                (SELECT jsonb_agg(page ORDER BY page.created_at DESC, page.id)
                 FROM (
                   SELECT id, company_id, role, card->>'headline' AS title, created_at
                   FROM public.current_insights
                   WHERE status='published'
                   ORDER BY created_at DESC, id
                   LIMIT %s OFFSET %s
                 ) AS page),
                '[]'::jsonb
              ) AS items""",
            (limit, offset),
        ).fetchone()


@router.get("/published-cards/{insight_id}")
def published_card(insight_id: str, authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    with conn:
        row = conn.execute(
            """SELECT card FROM public.current_insights
               WHERE id=%s AND status='published'""",
            (insight_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "published_card_not_found")
    return {"status": "published", "card": row["card"]}


@router.get("/candidates")
def candidates(authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    with conn:
        rows = conn.execute("""SELECT c.id,j.company_id,j.role,j.pipeline_version,c.verification_status,
            c.payload->>'title' AS title,c.payload#>>'{ml_payload,event,event_type}' AS topic
            FROM insight_candidates c JOIN recommendation_jobs j ON j.id=c.job_id ORDER BY c.id""").fetchall()
    return {"items": rows}


@router.get("/jobs")
def jobs(authorization: str | None = Header(default=None)):
    from ml.mvp_integration.intake import explanation_for

    conn, _ = connect_admin(authorization)
    with conn:
        rows = conn.execute("""SELECT * FROM (
            SELECT j.id::text AS id, j.company_id, j.role, j.status, j.outcome,
                   j.created_at, n.payload->>'title' AS title, 'recommendation' AS kind, j.last_error,
                   NULL::text AS explanation
            FROM recommendation_jobs j
            JOIN news_input_versions n ON n.id=j.news_input_version_id
            UNION ALL
            SELECT a.id, a.company_id, a.business_role, a.status, a.result->>'outcome',
                   a.created_at, COALESCE(NULLIF(a.input->>'title', ''), 'Проверка новости по ссылке'),
                   'analysis', a.error->>'message', COALESCE(a.result->>'explanation', a.error->>'message')
            FROM admin_analyses a
            ) AS history ORDER BY created_at DESC, kind, id DESC LIMIT 25""").fetchall()
        for row in rows:
            if row["kind"] == "recommendation":
                row["id"] = int(row["id"])
                if row["status"] == "completed" and row["outcome"] != "candidate":
                    row["explanation"] = explanation_for(conn, row["id"])
    return {"items": rows}


def read_event_scope_cards(conn):
    if (
        conn.execute("SELECT to_regclass('run_artifacts') AS relation").fetchone()[
            "relation"
        ]
        is None
    ):
        return []
    return conn.execute("""SELECT artifact_key AS id, payload->'card' AS card
            FROM run_artifacts
            WHERE arm='v4' AND stage='role' AND payload->>'status'='card'
              AND jsonb_typeof(payload->'card')='object'
            ORDER BY payload#>>'{card,headline}', payload#>>'{card,company_id}',
                     payload#>>'{card,role}', artifact_key""").fetchall()


@router.get("/event-scope-cards")
def event_scope_cards(authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    try:
        with conn:
            dsn = os.getenv("ML_EVENT_SCOPE_DATABASE_URL")
            if dsn:
                with psycopg.connect(
                    dsn, connect_timeout=3, row_factory=dict_row
                ) as scope:
                    scope.execute("SET TRANSACTION READ ONLY")
                    scope.execute("SET LOCAL statement_timeout = '5s'")
                    rows = read_event_scope_cards(scope)
            else:
                rows = read_event_scope_cards(conn)
    except psycopg.Error:
        raise HTTPException(503, "event_scope_unavailable") from None
    return JSONResponse({"items": rows}, headers={"Cache-Control": "no-store"})


@router.get("/candidates/{candidate_id}")
def candidate(candidate_id: int, authorization: str | None = Header(default=None)):
    conn, _ = connect_admin(authorization)
    with conn:
        return preview(conn, candidate_id)


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    candidate_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    card_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm: bool


@router.post("/candidates/{candidate_id}/approve")
def approve(
    candidate_id: int, body: Approval, authorization: str | None = Header(default=None)
):
    conn, reviewer = connect_admin(authorization)
    with conn:
        current = preview(conn, candidate_id)
        if (
            not body.confirm
            or body.candidate_hash != current["candidate_hash"]
            or body.card_hash != current["card_hash"]
        ):
            raise HTTPException(409, "explicit_review_of_current_content_required")
        receipt = {
            "schema_version": "ml-human-review/1",
            "candidate_id": candidate_id,
            "candidate_hash": body.candidate_hash,
            "card_hash": body.card_hash,
            "human_approved": True,
            "reviewer": reviewer,
            "reviewed_at": datetime.now(UTC).isoformat(),
            "ratings": current["ratings"],
            "authorization": {"source": "authenticated_admin_review_click"},
        }
        try:
            insight_id = publish(conn, candidate_id, current["card"], receipt)
        except ValueError as error:
            raise HTTPException(409, "publication_validation_failed") from error
    return {"published": True, "insight_id": insight_id}


@router.post("/candidates/{candidate_id}/reject")
def reject(candidate_id: int, authorization: str | None = Header(default=None)):
    conn, reviewer = connect_admin(authorization)
    with conn:
        row = conn.execute(
            "UPDATE insight_candidates SET verification_status='rejected' WHERE id=%s AND verification_status='review_required' RETURNING id",
            (candidate_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(409, "candidate_not_pending_review")
        conn.execute(
            """INSERT INTO audit_events(source,kind,user_id,access_role,action,target,status,details)
            VALUES('py-ai','tool_call',%s,'admin','reject_candidate',%s,'ok',%s)""",
            (reviewer, str(candidate_id), Jsonb({"candidate_id": candidate_id})),
        )
    return {"rejected": True, "candidate_id": candidate_id}
