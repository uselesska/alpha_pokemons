"""Private Go→Python API for grounded, offline card questions and news intake."""

import json
import os
import re
import time
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field
from radar_ai.schemas.insight import Insight, Role

from ml.mvp_integration.review_api import router as review_router
from ml.semantic_feed_v1.semantic import fingerprint

app = FastAPI(title="Radar offline integration", version="0.1.0")
app.include_router(review_router)


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_tokens: int | None = Field(default=None, ge=1)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    company_id: str = Field(pattern=r"^U_[0-9]+$")
    role: Role
    insight_id: str
    question: str = Field(min_length=1, max_length=4000)
    insight: Insight
    profile: dict[str, Any] | None
    budget: Budget


def retrieve_answer(card, question):
    """Select verified claims; never complete facts with model or world knowledge."""
    text = question.casefold()
    if re.search(
        r"сколько|сумм|размер|на сколько|насколько.*(прибыл|расход)|марж", text
    ):
        return (
            "insufficient_data",
            [],
            [
                "В карточке нет подтверждённых сумм долга, условий договоров или расчёта денежного эффекта."
            ],
        )
    if re.search(r"альф|позиц.*банк|банк.*счита|банк.*ожида|прогноз.*банк", text):
        claims = card["bank_view"]
    elif re.search(r"риск|угроз|опас", text):
        claims = card["risks"]
    elif re.search(r"возможност|выгод|польз", text):
        claims = card["opportunities"]
    elif re.search(r"делать|действ|провер|уточн|договор|плавающ|рефинанс", text):
        claims = card["actions"] + card["why_it_matters"][:1]
    elif re.search(r"произош|событи|решени|ставк|новост|дата|когда", text):
        claims = card["event"]["facts"] + card["why_it_matters"][:1]
    elif re.search(r"компани|бизнес|значит|влиян|почему|затрат|финанс", text):
        claims = card["why_it_matters"]
    else:
        return (
            "out_of_scope",
            [],
            [
                "Могу пояснить событие, риски, возможности, вопросы для вашей роли и позицию банка из этой карточки."
            ],
        )
    if not claims:
        return (
            "insufficient_data",
            [],
            ["В проверенной карточке нет подтверждённых сведений по этому вопросу."],
        )
    fields = ("kind", "text", "source_ids", "feature_refs")
    selected = [{key: claim[key] for key in fields} for claim in claims[:12]]
    return (
        "answered",
        selected,
        [
            "Ответ основан только на проверенной карточке; новые источники не запрашивались."
        ],
    )


@app.get("/health")
def health():
    with psycopg.connect(os.environ["DATABASE_URL"], connect_timeout=2) as conn:
        conn.execute("SELECT 1")
    from ml.mvp_integration.bounded_inference import MAX_REQUESTS

    return {
        "status": "ok",
        "live_inference": "bounded_worker",
        "max_new_requests": MAX_REQUESTS,
    }


@app.post("/agent/chat")
def chat(request: ChatRequest):
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        row = conn.execute(
            """SELECT i.card FROM insights i JOIN users u ON u.id=%s
            WHERE i.id=%s AND i.company_id=%s AND i.role=%s AND i.status='published'
              AND u.active AND u.company_id=i.company_id AND u.business_role=i.role""",
            (
                request.user_id,
                request.insight_id,
                request.company_id,
                request.role.value,
            ),
        ).fetchone()
        if row is None:
            raise HTTPException(403, "card_context_unavailable")
        card = row["card"]
        if fingerprint(request.insight.model_dump(mode="json")) != fingerprint(card):
            raise HTTPException(409, "card_snapshot_mismatch")
        outcome, claims, gaps = retrieve_answer(card, request.question)
        source_ids = list(
            dict.fromkeys(source for claim in claims for source in claim["source_ids"])
        )
        features = list(
            dict.fromkeys(ref for claim in claims for ref in claim["feature_refs"])
        )
        trace_id = "tr_chat_" + uuid4().hex
        summary = "Подобраны подтверждённые утверждения из опубликованной карточки"
        now = datetime.now(UTC)
        conn.execute(
            """INSERT INTO agent_traces(id,purpose,company_id,role,insight_id,user_id,request_id,
            status,outcome,plan,steps_count,started_at,finished_at)
            VALUES(%s,'chat',%s,%s,%s,%s,%s,'completed',%s,%s,1,%s,%s)""",
            (
                trace_id,
                request.company_id,
                request.role.value,
                request.insight_id,
                request.user_id,
                request.request_id,
                "relevant" if outcome == "answered" else "insufficient_data",
                Jsonb(["Найти ответ в проверенной карточке"]),
                now,
                now,
            ),
        )
        conn.execute(
            """INSERT INTO agent_trace_steps(trace_id,seq,stage,name,status,summary,source_ids,feature_refs)
            VALUES(%s,1,'tool','retrieve_verified_card_claims','ok',%s,%s,%s)""",
            (trace_id, summary, source_ids, features),
        )
        conn.execute(
            """INSERT INTO audit_events(source,kind,user_id,company_id,action,target,status,trace_id,request_id,details)
            VALUES('py-ai','tool_call',%s,%s,'retrieve_verified_card_claims',%s,'ok',%s,%s,%s)""",
            (
                request.user_id,
                request.company_id,
                request.insight_id,
                trace_id,
                request.request_id,
                Jsonb(
                    {
                        "outcome": outcome,
                        "new_paid_calls": 0,
                        "question_chars": len(request.question),
                    }
                ),
            ),
        )
    events = [
        {
            "type": "step",
            "seq": 1,
            "stage": "tool",
            "name": "retrieve_verified_card_claims",
            "status": "running",
            "summary": "Проверяем сведения карточки",
            "source_ids": [],
            "feature_refs": [],
            "duration_ms": None,
        },
        {
            "type": "step",
            "seq": 1,
            "stage": "tool",
            "name": "retrieve_verified_card_claims",
            "status": "ok",
            "summary": summary,
            "source_ids": source_ids,
            "feature_refs": features,
            "duration_ms": None,
        },
        {
            "type": "answer",
            "outcome": outcome,
            "claims": claims,
            "sources": [],
            "data_gaps": gaps,
        },
        {
            "type": "done",
            "trace_id": trace_id,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "cost_rub": 0},
        },
    ]
    return StreamingResponse(
        (
            "event: "
            + event["type"]
            + "\ndata: "
            + json.dumps(event, ensure_ascii=False)
            + "\n\n"
            for event in events
        ),
        media_type="text/event-stream",
    )


class NewsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    link: str | None = None
    title: str = Field(min_length=1, max_length=500)
    text: str = Field(min_length=1, max_length=60000)
    published_at: datetime | None = None
    author: str = ""


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    request_id: str
    user_id: str
    company_id: str = Field(pattern=r"^U_[0-9]+$")
    role: Role
    profile: dict[str, Any]
    news: NewsRequest


@app.post("/agent/insight")
def analyze(request: AnalysisRequest):
    from ml.fulltext_recommendations.contracts import News
    from ml.mvp_integration.autonomous import publish_candidate
    from ml.mvp_integration.intake import explanation_for, submit

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        user = conn.execute(
            "SELECT access_role,active FROM users WHERE id=%s", (request.user_id,)
        ).fetchone()
        if not user or not user["active"] or user["access_role"] != "admin":
            raise HTTPException(403, "admin_required")
        if request.profile.get("company_id") != request.company_id:
            raise HTTPException(409, "profile_identity_mismatch")
        reviewed = conn.execute(
            "SELECT to_regclass('ml_candidate_reviews') AS table_name"
        ).fetchone()["table_name"]
        row = (
            conn.execute(
                """SELECT i.card FROM news_input_versions n
            JOIN recommendation_jobs j ON j.news_input_version_id=n.id
            JOIN insight_candidates c ON c.job_id=j.id
            JOIN ml_candidate_reviews r ON r.candidate_id=c.id JOIN insights i ON i.id=r.insight_id
            WHERE j.company_id=%s AND j.role=%s AND i.status='published'
              AND n.payload->>'title'=%s AND n.payload->>'body'=%s
              AND (%s::text IS NULL OR n.payload->>'url'=%s)
            ORDER BY i.created_at DESC LIMIT 1""",
                (
                    request.company_id,
                    request.role.value,
                    request.news.title,
                    request.news.text,
                    request.news.link,
                    request.news.link,
                ),
            ).fetchone()
            if reviewed
            else None
        )
        if row:
            return {
                "outcome": "relevant",
                "explanation": "Точный текст уже разобран и проверен; возвращена сохранённая карточка этой компании и роли.",
                "insight": row["card"],
            }
        # Reuse the exact immutable publication, even if it has not been analyzed
        # for this company/role. Never replace source time or provenance.
        saved = conn.execute(
            "SELECT payload FROM news_input_versions WHERE payload->>'title'=%s AND payload->>'body'=%s AND (%s::text IS NULL OR payload->>'url'=%s) ORDER BY id DESC LIMIT 1",
            (
                request.news.title,
                request.news.text,
                request.news.link,
                request.news.link,
            ),
        ).fetchone()
        if saved:
            news = News.model_validate(saved["payload"])
        else:
            if not request.news.link:
                raise HTTPException(422, "source_url_required")
            published = request.news.published_at
            if published is not None and published.utcoffset() is None:
                raise HTTPException(422, "source_date_requires_timezone")
            news = News(
                schema_version="news-fulltext/1",
                id="manual_" + fingerprint(request.news.link)[:12],
                source_id="manual",
                url=request.news.link,
                title=request.news.title,
                body=request.news.text,
                published_at=(published or datetime.now(UTC)).isoformat(),
                date_guessed=published is None,
                categories=[],
                text_origin="article",
                author=request.news.author,
            )
        frozen = conn.execute(
            "SELECT payload FROM company_profile_versions WHERE company_id=%s ORDER BY id DESC LIMIT 1",
            (request.company_id,),
        ).fetchone()
        if not frozen:
            raise HTTPException(409, "frozen_company_profile_required")
        job_id = submit(conn, news, frozen["payload"], request.role.value)
        conn.commit()
    # Dedicated recommendation worker owns execution, leases and paid ledger.
    # Poll without retaining a transaction/connection during inference.
    deadline = time.monotonic() + 260
    while time.monotonic() < deadline:
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            job = conn.execute(
                "SELECT status,outcome,last_error FROM recommendation_jobs WHERE id=%s",
                (job_id,),
            ).fetchone()
            if job["status"] == "failed":
                if job["last_error"] in (
                    "semantic_attempt_limit",
                    "offline_cache_miss",
                    "gateway_budget_margin_exhausted",
                ):
                    raise HTTPException(
                        503, "new_news_requires_budgeted_live_processing"
                    )
                raise HTTPException(503, "recommendation_processing_failed")
            if job["status"] == "completed":
                if job["outcome"] != "candidate":
                    return {
                        "outcome": job["outcome"],
                        "explanation": explanation_for(conn, job_id),
                        "insight": None,
                    }
                candidate = conn.execute(
                    "SELECT id FROM insight_candidates WHERE job_id=%s", (job_id,)
                ).fetchone()
                insight_id = publish_candidate(conn, candidate["id"])
                card = conn.execute(
                    "SELECT card FROM insights WHERE id=%s", (insight_id,)
                ).fetchone()["card"]
                return {
                    "outcome": "relevant",
                    "explanation": "Новость обработана основным ML-обработчиком. Карточка прошла автоматические проверки и опубликована в локальном демо по разрешению пользователя.",
                    "insight": card,
                }
        time.sleep(1)
    raise HTTPException(503, "recommendation_still_processing")
