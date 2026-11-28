"""Трасса вопроса по карточке: agent_traces, agent_trace_steps и audit_events (критерий 12, ограничение 6).

Агент отдаёт события по agent-event.schema.json; ChatTrace собирает из них завершённые шаги и итог, а после
прогона пишет всё одной транзакцией. Токены шага — прирост usage LLM-клиента с конца прошлого шага: агент
отдаёт итог шага сразу после вызова модели. По user_id трассы go-api считает дневной лимит токенов (quota).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from radar_ai.llm.client import Usage

log = logging.getLogger(__name__)

# outcome ответа (agent-event.schema.json) → agent_traces.outcome
OUTCOMES = {"answered": "relevant", "insufficient_data": "insufficient_data", "out_of_scope": "not_relevant"}
# Стадии с вызовом LLM: в журнал аудита они идут как llm_call, инструменты — как tool_call.
LLM_STAGES = ("plan", "llm", "revise")


@dataclass
class ChatTrace:
    request_id: str
    user_id: str
    company_id: str
    role: str
    insight_id: str
    usage: Callable[[], Usage] | None = None  # usage LLM-клиента; None — прогон без модели
    models: dict[str, str] = field(default_factory=dict)  # имя шага или стадия → модель
    trace_id: str = field(default_factory=lambda: "tr_chat_" + uuid4().hex)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    steps: list[dict[str, Any]] = field(default_factory=list)
    plan: list[str] = field(default_factory=list)
    outcome: str | None = None
    error: str | None = None
    _counted: tuple[int, int] = (0, 0)

    def observe(self, event: dict[str, Any]) -> None:
        """Учесть событие потока; шаг в статусе running пропускаем — пишем только итог шага."""
        match event["type"]:
            case "step" if event["status"] != "running":
                prompt, completion = self._tokens()
                finished = datetime.now(UTC)
                ms = event["duration_ms"]
                self.steps.append(
                    {
                        **event,
                        "summary": (event["summary"] or "")[:500] or None,
                        "model": self.models.get(event["name"])
                        or self.models.get(
                            "llm" if event["stage"] == "critic" and (prompt or completion) else event["stage"]
                        ),
                        "prompt_tokens": prompt,
                        "completion_tokens": completion,
                        "started_at": finished - timedelta(milliseconds=ms or 0),
                    }
                )
                if event["stage"] == "plan" and event["status"] == "ok" and event["summary"]:
                    self.plan = [event["summary"]]
            case "answer":
                self.outcome = OUTCOMES[event["outcome"]]
            case "error":
                self.error = event["code"]

    def _tokens(self) -> tuple[int | None, int | None]:
        if self.usage is None:
            return None, None
        u = self.usage()
        prompt, completion = u.prompt_tokens - self._counted[0], u.completion_tokens - self._counted[1]
        self._counted = (u.prompt_tokens, u.completion_tokens)
        return prompt, completion

    async def save(self, database_url: str) -> str | None:
        """Записать трассу; trace_id или None, если БД недоступна (ответ пользователю это не ломает)."""
        try:
            async with (
                await psycopg.AsyncConnection.connect(database_url, connect_timeout=3) as conn,
                conn.transaction(),
            ):
                await self._write(conn)
        except psycopg.Error:
            log.exception("трасса %s не записана", self.trace_id)
            return None
        return self.trace_id

    async def _write(self, conn: psycopg.AsyncConnection) -> None:
        usage = self.usage() if self.usage is not None else Usage()
        outcome = None if self.error else self.outcome
        await conn.execute(
            """INSERT INTO agent_traces (id, purpose, company_id, role, insight_id, user_id, request_id, status,
                outcome, plan, steps_count, critic_iterations, prompt_tokens, completion_tokens, error,
                started_at, finished_at)
            VALUES (%s, 'chat', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, now())""",
            (
                self.trace_id,
                self.company_id,
                self.role,
                self.insight_id,
                self.user_id,
                self.request_id,
                "failed" if outcome is None else "completed",
                outcome,
                Jsonb(self.plan),
                len(self.steps),
                sum(s["stage"] == "revise" for s in self.steps),
                usage.prompt_tokens,
                usage.completion_tokens,
                self.error if outcome is None else None,
                self.started_at,
            ),
        )
        for s in self.steps:
            await conn.execute(
                """INSERT INTO agent_trace_steps (trace_id, seq, stage, name, status, summary, source_ids,
                    feature_refs, model, prompt_tokens, completion_tokens, duration_ms, started_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    self.trace_id,
                    s["seq"],
                    s["stage"],
                    s["name"],
                    s["status"],
                    s["summary"],
                    s["source_ids"],
                    s["feature_refs"],
                    s["model"],
                    s["prompt_tokens"],
                    s["completion_tokens"],
                    s["duration_ms"],
                    s["started_at"],
                ),
            )
            llm = s["stage"] in LLM_STAGES or (s["stage"] == "critic" and s["model"] is not None)
            if not llm and s["stage"] != "tool":
                continue
            await conn.execute(
                """INSERT INTO audit_events (at, source, kind, request_id, trace_id, user_id, company_id,
                    access_role, action, target, status, duration_ms, model, prompt_tokens, completion_tokens, details)
                VALUES (%s, 'py-ai', %s, %s, %s, %s, %s, 'company_user', %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    s["started_at"],
                    "llm_call" if llm else "tool_call",
                    self.request_id,
                    self.trace_id,
                    self.user_id,
                    self.company_id,
                    s["name"],
                    self.insight_id,
                    "error" if s["status"] == "error" else "ok",
                    s["duration_ms"],
                    s["model"] if llm else None,
                    s["prompt_tokens"] if llm else None,
                    s["completion_tokens"] if llm else None,
                    Jsonb({"seq": s["seq"], "purpose": "chat"}),
                ),
            )
