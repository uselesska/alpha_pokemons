"""Внутренний HTTP API (contracts/internal-api)."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import anyio
import psycopg
from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse

from radar_ai.agent.analysis import AnalysisAgent, InsightRequest
from radar_ai.agent.chat import ChatAgent, ChatRequest
from radar_ai.agent.evidence import intent
from radar_ai.config import get_settings
from radar_ai.llm.client import LLMClient, LLMError
from radar_ai.research.search import search_research
from radar_ai.storage.traces import ChatTrace

log = logging.getLogger("radar_ai.api")
# Журнал сервиса в stdout контейнера (docker compose logs py-ai): вызовы LLM, ошибки агентов.
logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("radar_ai").setLevel(logging.INFO)

app = FastAPI(title="radar-ai", version="0.1.0")


@app.get("/health")
async def health() -> JSONResponse:
    """Healthcheck для docker-compose: 200 только если доступна БД."""
    try:
        async with await psycopg.AsyncConnection.connect(get_settings().database_url, connect_timeout=2) as conn:
            await conn.execute("SELECT 1")
    except psycopg.Error:
        return JSONResponse({"status": "db unavailable"}, status_code=503)
    return JSONResponse({"status": "ok"})


def _sse(event: dict[str, Any]) -> bytes:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n".encode()


@app.post("/agent/chat")
async def agent_chat(req: ChatRequest) -> StreamingResponse:
    """Ответ на вопрос по карточке потоком событий агента (agent-event.schema.json); run_started шлёт go-api."""
    settings = get_settings()

    async def stream() -> AsyncIterator[bytes]:
        try:
            llm = LLMClient.for_card_chat(settings)
        except LLMError as e:
            if not intent(req.question, req.history):
                yield _sse({"type": "error", "code": e.code, "message": e.message})
                yield _sse({"type": "done", "trace_id": None, "usage": None})
                return
            llm = None

        async def search(text: str, exclude: list[str]):
            return await search_research(settings.database_url, text, exclude)

        agent = ChatAgent(llm, search=search, max_critic_iterations=settings.agent_max_critic_iterations)
        models = {}
        if llm:
            models = {"plan": llm.model("plan"), "llm": llm.model("chat"), "revise": llm.model("chat")}
            if llm.chat_fallback_model:
                models["draft_answer_fallback"] = llm.chat_fallback_model
        trace = ChatTrace(
            request_id=req.request_id,
            user_id=req.user_id,
            company_id=req.company_id,
            role=req.role,
            insight_id=req.insight_id,
            usage=(lambda: llm.usage) if llm else None,
            models=models,
        )
        saved = False
        try:
            async for event in agent.run(req):
                if event["type"] == "error":
                    log.warning("chat %s: %s", req.request_id, event["code"])
                if event["type"] == "done":
                    event["trace_id"] = await trace.save(settings.database_url)
                    saved = True
                trace.observe(event)
                yield _sse(event)
        finally:
            # go-api закрыл поток посреди прогона: токены уже потрачены, лимит пользователя должен их видеть.
            if not saved:
                trace.error = trace.error or "client_closed"
                with anyio.CancelScope(shield=True):
                    await trace.save(settings.database_url)
            if llm:
                await llm.aclose()

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.post("/agent/insight")
async def agent_insight(req: InsightRequest) -> JSONResponse:
    """Проверка новости для компании и роли (AnalysisResult). go-api тело ошибки не читает: причина — в лог."""
    settings = get_settings()
    try:
        llm = LLMClient.from_settings(settings)
    except LLMError as e:
        log.warning("insight %s: %s", req.request_id, e.code)
        return JSONResponse({"code": e.code, "message": e.message}, status_code=503)

    async def search(text: str, exclude: list[str]):
        return await search_research(settings.database_url, text, exclude)

    agent = AnalysisAgent(llm, search=search, max_critic_iterations=1)
    try:
        result = await agent.run(req)
    except LLMError as e:
        log.warning("insight %s: %s — %s", req.request_id, e.code, e.message)
        return JSONResponse({"code": e.code, "message": e.message}, status_code=503)
    except Exception:
        log.exception("insight %s: сбой агента", req.request_id)
        return JSONResponse({"code": "ai_internal_error", "message": "внутренняя ошибка агента"}, status_code=503)
    finally:
        await llm.aclose()
    log.info("insight %s: %s, токенов %d", req.request_id, result["outcome"], llm.usage.total)
    return JSONResponse(result)
