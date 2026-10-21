"""Мок LLM для оркестратора: подделка ведёт себя как OpenAI-совместимый API, на который рассчитан LLM-клиент."""

import asyncio
import copy
import json

import httpx
import pytest
from fakes.llm import FakeLLM, embed
from pydantic import ValidationError

from radar_ai.schemas import Insight


def chat(client: httpx.Client, prompt: str, *, model: str = "qwen3.6-35b-a3b", system: str = "Ты аналитик.") -> dict:
    r = client.post(
        "/chat/completions",
        json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]},
    )
    r.raise_for_status()
    return r.json()


def test_chat_completion_shape(fake_llm: FakeLLM):
    fake_llm.reply("Ставка сохранена — кредиты не подешевеют.")
    body = chat(fake_llm.client(), "Что значит решение ЦБ?")

    choice = body["choices"][0]
    assert choice["message"] == {"role": "assistant", "content": "Ставка сохранена — кредиты не подешевеют."}
    assert choice["finish_reason"] == "stop"
    assert body["model"] == "qwen3.6-35b-a3b"
    usage = body["usage"]
    assert usage["total_tokens"] == usage["prompt_tokens"] + usage["completion_tokens"] > 0
    assert fake_llm.prompt_tokens == usage["prompt_tokens"]

    (call,) = fake_llm.calls
    assert call.path == "/v1/chat/completions"
    assert call.messages[-1]["content"] == "Что значит решение ЦБ?"


def test_replies_follow_script_order(fake_llm: FakeLLM):
    fake_llm.reply(json_body={"steps": ["get_company_profile", "search_alfa_research"]})
    fake_llm.reply(json_body={"headline": "черновик"})
    fake_llm.reply(json_body={"ok": True, "issues": []})
    client = fake_llm.client()

    steps = [json.loads(chat(client, p)["choices"][0]["message"]["content"]) for p in ("план", "черновик", "критик")]

    assert steps[0]["steps"][0] == "get_company_profile"
    assert steps[2] == {"ok": True, "issues": []}
    fake_llm.assert_all_used()


def test_when_and_model_route_replies(fake_llm: FakeLLM):
    fake_llm.reply("ответ критика", when="ПРОВЕРЬ черновик")
    fake_llm.reply("ответ планировщика", when=lambda call: call.messages[0]["content"] == "Ты планировщик.")
    fake_llm.reply("дешёвая классификация", model="gemma-4-26b-a4b")
    client = fake_llm.client()

    # Порядок запросов не совпадает с порядком записи — ответы всё равно находят свои запросы.
    assert chat(client, "Классифицируй новость", model="gemma-4-26b-a4b")["choices"][0]["message"]["content"] == (
        "дешёвая классификация"
    )
    assert chat(client, "проверь черновик карточки")["choices"][0]["message"]["content"] == "ответ критика"
    assert chat(client, "составь план", system="Ты планировщик.")["choices"][0]["message"]["content"] == (
        "ответ планировщика"
    )


def test_tool_calls(fake_llm: FakeLLM):
    fake_llm.reply(tool_calls=[{"name": "search_alfa_research", "arguments": {"query": "ключевая ставка", "k": 3}}])
    message = chat(fake_llm.client(), "Найди позицию банка")["choices"][0]

    assert message["finish_reason"] == "tool_calls"
    (tc,) = message["message"]["tool_calls"]
    assert tc["type"] == "function" and tc["id"] == "call_0"
    assert tc["function"]["name"] == "search_alfa_research"
    assert json.loads(tc["function"]["arguments"]) == {"query": "ключевая ставка", "k": 3}


def test_errors_and_timeout(fake_llm: FakeLLM):
    fake_llm.fail(429, message="rate limit")
    fake_llm.timeout()
    fake_llm.reply("после повтора")
    client = fake_llm.client()
    request = {"model": "m", "messages": [{"role": "user", "content": "x"}]}

    r = client.post("/chat/completions", json=request)
    assert r.status_code == 429
    assert r.json()["error"]["message"] == "rate limit"
    with pytest.raises(httpx.ReadTimeout):
        client.post("/chat/completions", json=request)
    assert client.post("/chat/completions", json=request).json()["choices"][0]["message"]["content"] == "после повтора"
    assert len(fake_llm.calls) == 3


def test_unscripted_request_fails_loudly(fake_llm: FakeLLM):
    fake_llm.reply("единственный ответ")
    client = fake_llm.client()
    chat(client, "первый")
    with pytest.raises(AssertionError, match="нет сценарного ответа на запрос №2"):
        chat(client, "лишний вызов LLM")


def test_rejects_malformed_requests(fake_llm: FakeLLM):
    fake_llm.reply("x", times=3)
    client = fake_llm.client()
    with pytest.raises(AssertionError, match="нет model"):
        client.post("/chat/completions", json={"messages": [{"role": "user", "content": "x"}]})
    with pytest.raises(AssertionError, match="неизвестная роль"):
        client.post("/chat/completions", json={"model": "m", "messages": [{"role": "bot", "content": "x"}]})
    assert client.post("/models", json={}).status_code == 404


def test_assert_all_used_reports_leftovers(fake_llm: FakeLLM):
    fake_llm.reply("план").reply("критик", when="проверь")
    chat(fake_llm.client(), "составь план")
    with pytest.raises(AssertionError, match="when='проверь'"):
        fake_llm.assert_all_used()


def test_async_client(fake_llm: FakeLLM):
    fake_llm.reply("async ok")

    async def run() -> str:
        async with fake_llm.async_client() as client:
            r = await client.post(
                "/chat/completions", json={"model": "m", "messages": [{"role": "user", "content": "x"}]}
            )
            return r.json()["choices"][0]["message"]["content"]

    assert asyncio.run(run()) == "async ok"


def test_embeddings_are_deterministic(fake_llm: FakeLLM):
    r = fake_llm.client().post("/embeddings", json={"model": "emb", "input": ["ставка", "ставка", "нефть"]})
    vectors = [d["embedding"] for d in r.json()["data"]]
    assert len(vectors[0]) == fake_llm.embedding_dim
    assert vectors[0] == vectors[1] != vectors[2]
    assert vectors[0] == embed("ставка", fake_llm.embedding_dim)
    assert all(-1 <= x <= 1 for x in vectors[0])


# ---------- как мок используется в тестах оркестратора ----------


def draft_with_self_check(client: httpx.Client, max_iterations: int) -> tuple[Insight, int]:
    """Минимальный цикл «черновик → проверка по контракту → доработка», как его будет гонять оркестратор.

    Ошибка валидации уходит модели в следующем сообщении; после max_iterations доработок — отказ.
    """
    messages = [{"role": "user", "content": "Собери карточку инсайта по схеме Insight."}]
    for attempt in range(max_iterations + 1):
        r = client.post("/chat/completions", json={"model": "glm-5.3-flash", "messages": messages})
        content = r.json()["choices"][0]["message"]["content"]
        try:
            return Insight.model_validate_json(content), attempt
        except ValidationError as e:
            messages += [
                {"role": "assistant", "content": content},
                {"role": "user", "content": f"Исправь карточку, ошибки валидации:\n{e}"},
            ]
    raise RuntimeError("черновик не прошёл самопроверку")


def test_self_check_loop_fixes_dangling_source(fake_llm: FakeLLM, insight_card: dict):
    broken = copy.deepcopy(insight_card)
    broken["risks"][0]["source_ids"].append("news:hallucinated")
    fake_llm.reply(json_body=broken)
    fake_llm.reply(json_body=insight_card, when="source_ids без записи в sources: news:hallucinated")

    insight, fixes = draft_with_self_check(fake_llm.client(), max_iterations=2)

    assert fixes == 1
    assert insight.id == insight_card["id"]
    fake_llm.assert_all_used()
    # Модель получила текст ошибки и свой прошлый ответ — контекст шагов сохраняется.
    assert [m["role"] for m in fake_llm.calls[1].messages] == ["user", "assistant", "user"]


def test_self_check_loop_gives_up(fake_llm: FakeLLM, insight_card: dict):
    broken = copy.deepcopy(insight_card)
    broken["bank_view"][0]["source_ids"] = ["news:cbr_rate_20260911"]  # позиция банка без материала банка
    fake_llm.reply(json_body=broken, times=3)

    with pytest.raises(RuntimeError, match="самопроверку"):
        draft_with_self_check(fake_llm.client(), max_iterations=2)
    assert len(fake_llm.calls) == 3  # 1 черновик + AGENT_MAX_CRITIC_ITERATIONS доработок, без бесконечного цикла
