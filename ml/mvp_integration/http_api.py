"""Private Go→Python API: card questions via the radar_ai agent and news intake."""

import json
import os
import re
import time
from datetime import UTC, datetime
from typing import Any

import anyio
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from radar_ai.agent.chat import ChatAgent, Turn
from radar_ai.agent.chat import ChatRequest as AgentRequest
from radar_ai.agent.evidence import intent
from radar_ai.config import get_settings
from radar_ai.llm.client import LLMClient, LLMError
from radar_ai.research.search import search_research
from radar_ai.schemas.insight import Insight, Role
from radar_ai.storage.traces import ChatTrace
from starlette.concurrency import run_in_threadpool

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
    history: list[Turn] = Field(default_factory=list, max_length=4)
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
    fields = ("kind", "text", "source_ids", "feature_refs", "citations")
    selected = [
        {key: claim[key] for key in fields if key in claim} for claim in claims[:12]
    ]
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


def verified_card(request):
    """Published card of this user's company and role, equal to the snapshot sent by Go."""
    with psycopg.connect(
        os.environ["DATABASE_URL"], connect_timeout=3, row_factory=dict_row
    ) as conn:
        row = conn.execute(
            """SELECT card_with_bank_sources(card_with_reprints(i.card)) AS card
            FROM current_insights i JOIN users u ON u.id=%s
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
    return card


def offline_events(card, question, seq, reason=None):
    """Fallback without a model: verified card claims only, as one tool step."""
    outcome, claims, gaps = retrieve_answer(card, question)
    if reason:
        gaps = gaps + [
            f"LLM-агент недоступен ({reason}): ответ собран из проверенных утверждений карточки без модели."
        ]
    source_ids = list(
        dict.fromkeys(source for claim in claims for source in claim["source_ids"])
    )
    features = list(
        dict.fromkeys(ref for claim in claims for ref in claim["feature_refs"])
    )
    step = {
        "type": "step",
        "seq": seq + 1,
        "stage": "tool",
        "name": "retrieve_verified_card_claims",
        "source_ids": [],
        "feature_refs": [],
        "duration_ms": None,
    }
    return [
        {**step, "status": "running", "summary": "Проверяем сведения карточки"},
        {
            **step,
            "status": "ok",
            "summary": "Подобраны подтверждённые утверждения из опубликованной карточки",
            "source_ids": source_ids,
            "feature_refs": features,
            "duration_ms": 0,
        },
        {
            "type": "answer",
            "outcome": outcome,
            "claims": claims,
            "sources": [],
            "data_gaps": gaps,
        },
    ]


async def answer_events(request, card, trace):
    """radar_ai ChatAgent (plan → tools → draft → critic); any failure falls back to card claims.

    Yields step… → answer → done with trace_id=None; the caller records the trace and fills it in.
    """
    settings = get_settings()
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "cost_rub": 0}
    seq, failure = 0, None
    try:
        llm = LLMClient.from_settings(settings, timeout=None, reasoning_effort="low")
    except LLMError as error:
        llm, failure = None, error.code
    if llm is not None:
        trace.usage = lambda: llm.usage
        trace.models = {
            "plan": llm.model("plan"),
            "llm": llm.model("chat"),
            "revise": llm.model("chat"),
        }
        if llm.chat_fallback_model:
            trace.models["draft_answer_fallback"] = llm.chat_fallback_model

    if llm is not None or intent(request.question, request.history, card.get("actions", [])):
        failure = None

        async def search(text, exclude):
            return await search_research(settings.database_url, text, exclude)

        agent = ChatAgent(
            llm,
            search=search,
            max_critic_iterations=settings.agent_max_critic_iterations,
            max_tokens=settings.llm_chat_max_tokens,
        )
        question = AgentRequest(
            request_id=request.request_id,
            user_id=request.user_id,
            company_id=request.company_id,
            role=request.role.value,
            insight_id=request.insight_id,
            question=request.question,
            history=request.history,
            insight=card,
            profile=request.profile,
            budget=request.budget.model_dump(),
        )
        try:
            async for event in agent.run(question):
                if event["type"] == "error":
                    failure = event["code"]
                    continue
                if event["type"] == "done":
                    usage = event["usage"]
                    break
                if event["type"] == "step":
                    seq = max(seq, event["seq"])
                trace.observe(event)
                yield event
        finally:
            if llm is not None:
                await llm.aclose()
    if failure is not None:
        question = request.question
        if request.history and re.fullmatch(
            r"(?:а\s+)?(?:почему|подробнее|поясни)[\s?!.]*",
            question.strip(),
            re.IGNORECASE,
        ):
            question = request.history[-1].question
        for event in offline_events(card, question, seq, failure):
            trace.observe(event)
            yield event
    yield {"type": "done", "trace_id": None, "usage": usage}


@app.post("/agent/chat")
async def chat(request: ChatRequest):
    card = await run_in_threadpool(verified_card, request)
    trace = ChatTrace(
        request_id=request.request_id,
        user_id=request.user_id,
        company_id=request.company_id,
        role=request.role.value,
        insight_id=request.insight_id,
    )

    async def stream():
        saved = False
        try:
            async for event in answer_events(request, card, trace):
                if event["type"] == "done":
                    event["trace_id"] = await trace.save(os.environ["DATABASE_URL"])
                    saved = True
                yield (
                    "event: "
                    + event["type"]
                    + "\ndata: "
                    + json.dumps(event, ensure_ascii=False)
                    + "\n\n"
                )
        finally:
            # Go closed the stream mid-run: tokens are spent, the quota must see them.
            if not saved:
                trace.error = trace.error or "client_closed"
                with anyio.CancelScope(shield=True):
                    await trace.save(os.environ["DATABASE_URL"])

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store"},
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


def same_publication(news, published, author):
    if author and author != news.author:
        return False
    if published is None:
        return True  # The caller already matched the exact URL, title and text.
    return (
        not news.date_guessed and datetime.fromisoformat(news.published_at) == published
    )


def same_reprint_context(copy, original):
    """A similarity cluster alone cannot justify replacing submitted evidence."""
    return (
        copy.title == original.title
        and copy.body == original.body
        and copy.author == original.author
        and copy.date_guessed == original.date_guessed
        and datetime.fromisoformat(copy.published_at)
        == datetime.fromisoformat(original.published_at)
    )


def insight_wait_seconds():
    """How long /agent/insight waits for the worker; keep it below go-api ANALYSIS_TIMEOUT."""
    try:
        value = int(os.environ.get("ML_INSIGHT_WAIT_SECONDS") or 260)
    except ValueError:
        raise ValueError("invalid_ML_INSIGHT_WAIT_SECONDS") from None
    return min(max(value, 10), 1800)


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
        published = request.news.published_at
        if published is not None and published.utcoffset() is None:
            raise HTTPException(422, "source_date_requires_timezone")
        link = request.news.link or (
            "https://admin-input.invalid/news/"
            + fingerprint({"title": request.news.title, "text": request.news.text})[:16]
        )
        # Keep two simultaneous undated submissions from inventing different publication dates.
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", ("intake:" + link,)
        )
        payload = None
        reprint_explanation = ""
        rows = conn.execute(
            """SELECT v.payload, copy.id AS duplicate_id, original_version.payload AS original_payload
            FROM news_input_heads h JOIN news_input_versions v ON v.id=h.version_id
            LEFT JOIN news copy ON copy.id=v.source_news_id AND copy.is_duplicate
            LEFT JOIN news original ON original.cluster_id=copy.cluster_id AND NOT original.is_duplicate
            LEFT JOIN current_news_inputs original_version ON original_version.source_news_id=original.id
            WHERE v.payload->>'url'=%s AND v.payload->>'title'=%s AND v.payload->>'body'=%s
            ORDER BY (v.payload->>'source_id'='manual'), v.id DESC""",
            (link, request.news.title, request.news.text),
        )
        for row in rows:
            try:
                candidate_news = News.model_validate(row["payload"])
            except ValidationError:
                continue
            if same_publication(candidate_news, published, request.news.author):
                selected = row["payload"]
                if row["duplicate_id"] is not None:
                    try:
                        original_news = News.model_validate(row["original_payload"])
                    except ValidationError:
                        return {
                            "outcome": "insufficient_data",
                            "explanation": "Материал отмечен как перепечатка, но проверяемая версия оригинала недоступна. Переданный текст не заменён другим источником.",
                            "insight": None,
                        }
                    if not same_reprint_context(candidate_news, original_news):
                        return {
                            "outcome": "insufficient_data",
                            "explanation": "Перепечатка отличается от текущего оригинала по тексту, заголовку, дате или автору. Требуется проверить расхождение источников; анализ оригинала не переиспользован вместо переданного материала.",
                            "insight": None,
                        }
                    selected = row["original_payload"]
                    reprint_explanation = "Передан материал, эквивалентный оригиналу по тексту, заголовку, дате и автору; использована версия оригинала со ссылками на перепечатки. "
                # Reuse the stored JSONB as written by Go, including any omitted optional fields.
                payload = selected
                break
        if payload is None:
            payload = News(
                schema_version="news-fulltext/1",
                id="manual_" + fingerprint(link)[:12],
                source_id="manual",
                url=link,
                title=request.news.title,
                body=request.news.text,
                published_at=(published or datetime.now(UTC))
                .astimezone(UTC)
                .isoformat(),
                date_guessed=published is None,
                categories=[],
                text_origin="article",
                author=request.news.author,
            ).model_dump()
        frozen = conn.execute(
            "SELECT payload FROM company_profile_versions WHERE company_id=%s ORDER BY id DESC LIMIT 1",
            (request.company_id,),
        ).fetchone()
        if not frozen:
            raise HTTPException(409, "frozen_company_profile_required")
        # Admin check runs in the urgent lane, in parallel with the main queue.
        job_id = submit(
            conn, payload, frozen["payload"], request.role.value, priority=1
        )
        if conn.execute("SELECT to_regclass('ml_candidate_reviews') AS t").fetchone()[
            "t"
        ]:
            reviewed = conn.execute(
                """SELECT card_with_bank_sources(card_with_reprints(i.card)) AS card FROM insight_candidates c
                JOIN ml_candidate_reviews r ON r.candidate_id=c.id
                JOIN current_insights i ON i.id=r.insight_id
                WHERE c.job_id=%s AND i.status='published'""",
                (job_id,),
            ).fetchone()
            if reviewed:
                return {
                    "outcome": "relevant",
                    "explanation": reprint_explanation
                    + "Проверенная карточка для этой версии источника и профиля.",
                    "insight": reviewed["card"],
                }
        conn.commit()
    # Dedicated recommendation worker owns execution, leases and paid ledger.
    # Poll without retaining a transaction/connection during inference.
    deadline = time.monotonic() + insight_wait_seconds()
    while time.monotonic() < deadline:
        with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
            job = conn.execute(
                "SELECT status,outcome,last_error FROM recommendation_jobs WHERE id=%s",
                (job_id,),
            ).fetchone()
            if job["status"] == "failed":
                if job["last_error"] == "superseded_news_version":
                    raise HTTPException(409, "source_updated_during_analysis")
                if job["last_error"] in (
                    "semantic_attempt_limit",
                    "offline_cache_miss",
                    "gateway_budget_margin_exhausted",
                    "gateway_not_configured",
                ):
                    raise HTTPException(
                        503, "new_news_requires_budgeted_live_processing"
                    )
                raise HTTPException(503, "recommendation_processing_failed")
            if job["status"] == "completed":
                if job["outcome"] != "candidate":
                    return {
                        "outcome": job["outcome"],
                        "explanation": reprint_explanation
                        + explanation_for(conn, job_id),
                        "insight": None,
                    }
                candidate = conn.execute(
                    "SELECT id FROM insight_candidates WHERE job_id=%s", (job_id,)
                ).fetchone()
                try:
                    insight_id = publish_candidate(conn, candidate["id"])
                except ValueError as exc:
                    if str(exc) == "superseded_news_version":
                        raise HTTPException(
                            409, "source_updated_during_analysis"
                        ) from exc
                    raise
                visible = conn.execute(
                    "SELECT card_with_bank_sources(card_with_reprints(card)) AS card FROM current_insights WHERE id=%s AND status='published'",
                    (insight_id,),
                ).fetchone()
                if not visible:
                    raise HTTPException(409, "source_updated_during_analysis")
                card = visible["card"]
                return {
                    "outcome": "relevant",
                    "explanation": reprint_explanation
                    + "Новость обработана основным ML-обработчиком. Карточка прошла автоматические проверки и опубликована в локальном демо по разрешению пользователя.",
                    "insight": card,
                }
        time.sleep(1)
    raise HTTPException(503, "recommendation_still_processing")
