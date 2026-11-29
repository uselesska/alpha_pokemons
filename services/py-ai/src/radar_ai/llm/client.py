"""OpenAI-совместимый клиент LLM (шлюз хакатона, LLM_BASE_URL) — единая точка обращения к моделям.

Модель выбирается по задаче из настроек. Ответ — JSON по pydantic-схеме: сначала `response_format: json_schema`,
если шлюз его не принимает (400) — повтор с `json_object` и схемой в промпте. Токены считаются по `usage` ответа.
"""

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from radar_ai.config import Settings

# Потолок лимита ответа при повторе: рассуждение модели + JSON ответа.
MAX_TOKENS_CAP = 8000
MAX_ATTEMPTS = 3  # Общий лимит, включая совместимость шлюза и исправление ответа.
RETRY_PAUSE = 0.5
DEFAULT_TIMEOUT = 45
CONNECT_TIMEOUT = 5.0

log = logging.getLogger(__name__)


class LLMError(Exception):
    """Ошибка обращения к модели; `code` уходит в событие error чата (agent-event.schema.json)."""

    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMClient:
    """Клиент на httpx; в тестах вместо сети подставляется `FakeLLM.async_client()`."""

    def __init__(
        self,
        http: httpx.AsyncClient,
        models: dict[str, str],
        *,
        timeout: float | None = DEFAULT_TIMEOUT,
        reasoning_effort: str | None = None,
    ) -> None:
        self._http = http
        self._models = models
        self._timeout = timeout
        self._reasoning_effort = reasoning_effort
        self.usage = Usage()

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        timeout: float | None = DEFAULT_TIMEOUT,
        *,
        reasoning_effort: str | None = None,
        single_model: str | None = None,
    ) -> "LLMClient":
        if not settings.llm_base_url or not settings.llm_api_key:
            raise LLMError("ai_not_configured", "LLM не настроен: задайте LLM_BASE_URL и LLM_API_KEY")
        chat = single_model or settings.llm_model_chat or settings.llm_model_reasoning
        if not chat:
            raise LLMError("ai_not_configured", "LLM не настроен: задайте LLM_MODEL_CHAT")
        http = httpx.AsyncClient(
            base_url=settings.llm_base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            # An unlimited generation window must still detect an unreachable gateway.
            timeout=httpx.Timeout(None, connect=CONNECT_TIMEOUT) if timeout is None else timeout,
        )
        models = {"chat": chat, "plan": single_model or settings.llm_model_classify or chat}
        if not single_model and settings.llm_model_reasoning and settings.llm_model_reasoning != chat:
            models["chat_fallback"] = settings.llm_model_reasoning
        return cls(http, models, timeout=timeout, reasoning_effort=reasoning_effort)

    @classmethod
    def for_card_chat(cls, settings: Settings) -> "LLMClient":
        return cls.from_settings(
            settings, timeout=None, reasoning_effort="low", single_model=settings.llm_card_chat_model
        )

    @property
    def timeout(self) -> float | None:
        return self._timeout

    @property
    def chat_fallback_model(self) -> str | None:
        return self._models.get("chat_fallback")

    def model(self, task: str) -> str:
        """Модель задачи — для трассы и журнала аудита."""
        return self._models[task]

    async def aclose(self) -> None:
        await self._http.aclose()

    async def structured[T: BaseModel](
        self,
        task: str,
        schema: type[T],
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 1500,
        timeout: float | None = None,
    ) -> T:
        """Ответ по схеме в пределах общего тайм-аута и числа запросов."""
        model = self._models[task]
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": max_tokens,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "strict": False, "schema": schema.model_json_schema()},
            },
        }
        if self._reasoning_effort is not None:
            body["reasoning_effort"] = self._reasoning_effort
        try:
            async with asyncio.timeout(self._timeout if timeout is None else timeout):
                return await self._structured(schema, body)
        except TimeoutError as e:
            raise LLMError("ai_timeout", "модель не ответила вовремя") from e

    async def _structured[T: BaseModel](self, schema: type[T], body: dict[str, Any]) -> T:
        retried = expanded = repaired = False
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                content = await self._complete(body)
            except LLMError as e:
                if attempt == MAX_ATTEMPTS:
                    raise
                if e.code == "ai_bad_request" and body["response_format"]["type"] == "json_schema":
                    body["response_format"] = {"type": "json_object"}
                elif e.retryable and not retried:
                    retried = True
                    log.warning("LLM: временный сбой, повтор через %.1f с", RETRY_PAUSE)
                    await asyncio.sleep(RETRY_PAUSE)
                else:
                    raise
                continue
            if content is None:
                if expanded or attempt == MAX_ATTEMPTS or body["max_tokens"] >= MAX_TOKENS_CAP:
                    raise LLMError("ai_invalid_response", "LLM вернул пустой ответ")
                expanded = True
                body["max_tokens"] = min(body["max_tokens"] * 3, MAX_TOKENS_CAP)
                continue
            try:
                return schema.model_validate_json(_strip_fences(content))
            except ValidationError as e:
                if repaired or attempt == MAX_ATTEMPTS:
                    raise LLMError("ai_invalid_response", "модель вернула ответ не по схеме") from e
                repaired = True
                body["messages"] = [
                    *body["messages"],
                    {"role": "assistant", "content": content},
                    {
                        "role": "user",
                        "content": f"Ответ не прошёл проверку схемы: {e.errors()[:3]}. Верни исправленный JSON.",
                    },
                ]
        raise AssertionError("unreachable")

    async def _complete(self, body: dict[str, Any]) -> str | None:
        started = time.monotonic()
        try:
            resp = await self._http.post("/chat/completions", json=body)
        except httpx.TimeoutException as e:
            raise LLMError("ai_timeout", "модель не ответила вовремя") from e
        except httpx.TransportError as e:
            raise LLMError(
                "ai_unavailable", "нет связи с LLM, попробуйте ещё раз", retryable=isinstance(e, httpx.ConnectError)
            ) from e
        log.info(
            "LLM %s: HTTP %d за %.1f с, лимит ответа %d",
            body["model"],
            resp.status_code,
            time.monotonic() - started,
            body["max_tokens"],
        )
        if resp.status_code == 400:
            raise LLMError("ai_bad_request", "LLM отклонил запрос")
        if resp.status_code in (401, 403):
            raise LLMError("ai_unavailable", "LLM отклонил ключ доступа")
        if resp.status_code == 429:
            raise LLMError("budget_exhausted", "исчерпан лимит запросов к LLM")
        if resp.status_code == 504:
            raise LLMError("ai_timeout", "модель не ответила вовремя")
        if resp.status_code >= 400:
            raise LLMError(
                "ai_unavailable",
                f"LLM ответил ошибкой {resp.status_code}",
                retryable=resp.status_code in (502, 503),
            )
        try:
            data = resp.json()
            choice = data["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as e:
            raise LLMError("ai_invalid_response", "LLM вернул ответ не в формате OpenAI") from e
        usage = data.get("usage") or {}
        self.usage.prompt_tokens += int(usage.get("prompt_tokens") or 0)
        self.usage.completion_tokens += int(usage.get("completion_tokens") or 0)
        log.info(
            "LLM %s: токенов %s → %s, завершение %s",
            body["model"],
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
            choice.get("finish_reason"),
        )
        if not isinstance(content, str) or not content.strip():
            # Модели с рассуждением (Qwen3, GLM, DeepSeek) могут израсходовать весь лимит на рассуждение
            # и не дойти до ответа — один повтор с бо́льшим лимитом.
            if choice.get("finish_reason") == "length":
                return None
            raise LLMError("ai_invalid_response", "LLM вернул пустой ответ")
        return content


def _strip_fences(content: str) -> str:
    """Некоторые модели оборачивают JSON в ```json … ``` даже в JSON-режиме."""
    text = content.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    # Модель могла добавить рассуждение до JSON — берём от первой фигурной скобки.
    start = text.find("{")
    return text[start:] if start > 0 else text


def dumps(value: Any) -> str:
    """JSON для промпта: кириллица как есть, без лишних пробелов."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
