"""Сценарный LLM для тестов оркестратора: OpenAI-совместимый API без сети, ключа и дневного бюджета.

Клиент LLM ходит в `LLM_BASE_URL` через httpx. В тесте вместо сети подставляется `fake.transport`
(httpx.MockTransport), и код агента не отличает подделку от настоящей модели:

    def test_agent_fixes_draft_after_critic(fake_llm):
        fake_llm.reply(json_body=plan)                                  # план
        fake_llm.reply(json_body=draft_with_dangling_source)           # черновик
        fake_llm.reply(when="source_ids без записи", json_body=fixed)  # исправление после самопроверки
        run_agent(http=fake_llm.client())
        fake_llm.assert_all_used()
        assert len(fake_llm.calls) == 3

Ответы выдаются по порядку записи; `when=` и `model=` привязывают ответ к запросу (подстрока промпта, модель).
Запрос, на который ответа нет, роняет тест с понятным сообщением — так видно лишний вызов LLM.
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

ROLES = {"system", "user", "assistant", "tool"}


@dataclass
class Call:
    """Запрос, который получила подделка."""

    path: str
    body: dict[str, Any]
    headers: dict[str, str]

    @property
    def model(self) -> str:
        return self.body.get("model", "")

    @property
    def messages(self) -> list[dict[str, Any]]:
        return self.body.get("messages", [])

    @property
    def prompt(self) -> str:
        """Весь текст сообщений одной строкой — по нему ищет `when=`."""
        return "\n".join(m["content"] for m in self.messages if isinstance(m.get("content"), str))


Matcher = Callable[[Call], bool]


@dataclass
class _Reply:
    matcher: Matcher
    times: int
    status: int = 200
    content: str | None = None
    tool_calls: list[dict[str, Any]] | None = None
    error: dict[str, Any] | None = None
    timeout: bool = False
    label: str = ""


@dataclass
class FakeLLM:
    base_url: str = "http://fake-llm/v1"
    embedding_dim: int = 8
    calls: list[Call] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    _script: list[_Reply] = field(default_factory=list)

    # ---------- сценарий ----------

    def reply(
        self,
        content: str | None = None,
        *,
        json_body: Any = None,
        tool_calls: list[dict[str, Any]] | None = None,
        when: str | Matcher | None = None,
        model: str | None = None,
        times: int = 1,
    ) -> "FakeLLM":
        """Ответ модели: текст, JSON (сериализуется в content) или вызовы инструментов."""
        if json_body is not None:
            content = json.dumps(json_body, ensure_ascii=False)
        if content is None and not tool_calls:
            raise ValueError("нужен content, json_body или tool_calls")
        self._script.append(
            _Reply(_matcher(when, model), times, content=content, tool_calls=tool_calls, label=_label(when, model))
        )
        return self

    def fail(
        self, status: int = 503, *, message: str = "upstream error", when: str | Matcher | None = None, times: int = 1
    ) -> "FakeLLM":
        """HTTP-ошибка в формате OpenAI: 429 — лимит, 503 — модель недоступна, 400 — слишком длинный контекст."""
        error = {"message": message, "type": "fake_error", "code": status}
        self._script.append(_Reply(_matcher(when, None), times, status=status, error=error, label=_label(when, None)))
        return self

    def timeout(self, *, when: str | Matcher | None = None, times: int = 1) -> "FakeLLM":
        """Модель не ответила вовремя: клиент получит httpx.ReadTimeout."""
        self._script.append(_Reply(_matcher(when, None), times, timeout=True, label=_label(when, None)))
        return self

    def assert_all_used(self) -> None:
        """Все записанные ответы выданы: агент прошёл все шаги, которые ждал тест."""
        left = [r.label or "любой запрос" for r in self._script if r.times > 0]
        assert not left, f"FakeLLM: не выданы ответы для {left}; запросов было {len(self.calls)}"

    # ---------- подключение ----------

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    def client(self, **kwargs: Any) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, transport=self.transport, **kwargs)

    def async_client(self, **kwargs: Any) -> httpx.AsyncClient:
        return httpx.AsyncClient(base_url=self.base_url, transport=self.transport, **kwargs)

    # ---------- обработка запроса ----------

    def _handle(self, request: httpx.Request) -> httpx.Response:
        assert request.method == "POST", f"FakeLLM: ожидали POST, пришёл {request.method} {request.url}"
        try:
            body = json.loads(request.content or b"{}")
        except json.JSONDecodeError as e:
            raise AssertionError(f"FakeLLM: тело запроса не JSON: {e}") from e
        call = Call(path=request.url.path, body=body, headers=dict(request.headers))
        self.calls.append(call)

        if call.path.endswith("/chat/completions"):
            return self._chat(call, request)
        if call.path.endswith("/embeddings"):
            return self._embeddings(call)
        return httpx.Response(404, json={"error": {"message": f"unknown path {call.path}", "code": 404}})

    def _chat(self, call: Call, request: httpx.Request) -> httpx.Response:
        assert call.model, "FakeLLM: в запросе нет model"
        assert call.messages, "FakeLLM: в запросе нет messages"
        for m in call.messages:
            assert m.get("role") in ROLES, f"FakeLLM: неизвестная роль сообщения {m.get('role')!r}"

        reply = next((r for r in self._script if r.times > 0 and r.matcher(call)), None)
        if reply is None:
            raise AssertionError(
                f"FakeLLM: нет сценарного ответа на запрос №{len(self.calls)} "
                f"(model={call.model!r}, последнее сообщение: {call.prompt[-200:]!r})"
            )
        reply.times -= 1
        if reply.timeout:
            raise httpx.ReadTimeout("FakeLLM: timeout", request=request)
        if reply.error is not None:
            return httpx.Response(reply.status, json={"error": reply.error})

        prompt_tokens = estimate_tokens(call.prompt)
        completion_tokens = estimate_tokens(reply.content or json.dumps(reply.tool_calls, ensure_ascii=False))
        self.prompt_tokens += prompt_tokens
        self.completion_tokens += completion_tokens
        message: dict[str, Any] = {"role": "assistant", "content": reply.content}
        if reply.tool_calls:
            message["tool_calls"] = [_tool_call(i, tc) for i, tc in enumerate(reply.tool_calls)]
        return httpx.Response(
            200,
            json={
                "id": f"chatcmpl-fake-{len(self.calls)}",
                "object": "chat.completion",
                "created": 1_790_000_000,
                "model": call.model,
                "choices": [
                    {"index": 0, "message": message, "finish_reason": "tool_calls" if reply.tool_calls else "stop"}
                ],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens,
                },
            },
        )

    def _embeddings(self, call: Call) -> httpx.Response:
        inputs = call.body.get("input")
        texts = [inputs] if isinstance(inputs, str) else list(inputs or [])
        assert texts, "FakeLLM: в запросе эмбеддингов нет input"
        tokens = sum(estimate_tokens(t) for t in texts)
        self.prompt_tokens += tokens
        data = [
            {"object": "embedding", "index": i, "embedding": embed(t, self.embedding_dim)} for i, t in enumerate(texts)
        ]
        return httpx.Response(
            200,
            json={
                "object": "list",
                "data": data,
                "model": call.model,
                "usage": {"prompt_tokens": tokens, "total_tokens": tokens},
            },
        )


def estimate_tokens(text: str) -> int:
    """Грубая оценка токенов (≈4 символа на токен) — для тестов учёта бюджета, не настоящий токенизатор."""
    return max(1, len(text) // 4)


def embed(text: str, dim: int) -> list[float]:
    """Детерминированный «эмбеддинг»: одинаковый текст — одинаковый вектор, разный — разный."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return [round(digest[i % len(digest)] / 255 * 2 - 1, 6) for i in range(dim)]


def _tool_call(index: int, tc: dict[str, Any]) -> dict[str, Any]:
    args = tc.get("arguments", {})
    return {
        "id": tc.get("id", f"call_{index}"),
        "type": "function",
        "function": {
            "name": tc["name"],
            "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False),
        },
    }


def _matcher(when: str | Matcher | None, model: str | None) -> Matcher:
    def match(call: Call) -> bool:
        if model is not None and call.model != model:
            return False
        if when is None:
            return True
        if callable(when):
            return when(call)
        return when.lower() in call.prompt.lower()

    return match


def _label(when: str | Matcher | None, model: str | None) -> str:
    parts = []
    if isinstance(when, str):
        parts.append(f"when={when!r}")
    elif when is not None:
        parts.append(f"when={getattr(when, '__name__', 'callable')}")
    if model:
        parts.append(f"model={model!r}")
    return ", ".join(parts)
