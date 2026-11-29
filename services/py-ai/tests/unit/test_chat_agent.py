"""Чат по карточке (agent/chat.py) на сценарном LLM: порядок событий, критик, доработка, ошибки, бюджет."""

import asyncio
import json

import httpx
import pytest
from fakes.llm import FakeLLM

from radar_ai.agent.chat import ChatAgent, ChatRequest, Plan, Turn
from radar_ai.config import Settings
from radar_ai.llm.client import LLMClient
from radar_ai.research.search import ResearchHit
from radar_ai.schemas.insight import Claim

# Обязательные поля событий — как в contracts/schemas/agent-event.schema.json.
REQUIRED = {
    "step": {"type", "seq", "stage", "name", "status", "summary", "source_ids", "feature_refs", "duration_ms"},
    "answer": {"type", "outcome", "claims", "sources", "data_gaps"},
    "error": {"type", "code", "message"},
    "done": {"type", "trace_id", "usage"},
}
PLAN = {"plan": "Проверю граф платежей и выводы карточки.", "tools": ["get_counterparty_exposure", "get_card_analysis"]}


def request(card: dict, question: str = "Что это значит для наших покупателей?", max_tokens: int | None = None):
    return ChatRequest(
        request_id="req_1",
        user_id="usr_1",
        company_id=card["company_id"],
        role=card["role"],
        insight_id=card["id"],
        question=question,
        insight=card,
        profile=None,
        budget={"max_tokens": max_tokens},
    )


def run(fake: FakeLLM, req: ChatRequest, search=None, *, fallback: bool = False) -> list[dict]:
    async def go():
        models = {"chat": "qwen-chat", "plan": "gemma-plan"}
        if fallback:
            models["chat_fallback"] = "glm-fallback"
        llm = LLMClient(fake.async_client(), models)
        agent = ChatAgent(llm, search=search, max_critic_iterations=1)
        return [ev async for ev in agent.run(req)]

    return asyncio.run(go())


def check_protocol(events: list[dict]) -> dict:
    """Порядок событий как требует go-api: шаги (running → итог), затем answer или error, последним done."""
    for ev in events:
        assert set(ev) == REQUIRED[ev["type"]], ev
    *body, done = events
    assert done["type"] == "done"
    final = body[-1]
    assert final["type"] in ("answer", "error")
    steps = [e for e in body[:-1]]
    assert all(e["type"] == "step" for e in steps)
    seen: dict[int, str] = {}
    for s in steps:
        if s["status"] == "running":
            assert s["seq"] not in seen, f"seq {s['seq']} начат дважды"
        else:
            assert seen.get(s["seq"]) == "running", f"seq {s['seq']} закончен без running"
        seen[s["seq"]] = s["status"]
    assert all(status != "running" for status in seen.values()), "шаг не закончен"
    return final


def test_answer_with_plan_tools_and_critic(fake_llm, insight_card):
    fake_llm.reply(json_body=PLAN, model="gemma-plan")
    fake_llm.reply(
        json_body={
            "outcome": "answered",
            "claims": [
                {
                    "kind": "fact",
                    "text": "37% входящих платежей приходит от строительных компаний.",
                    "source_ids": ["graph:buyers_okved:41"],
                    "feature_refs": ["counterparty_okved:41"],
                },
                {
                    "kind": "ai_inference",
                    "text": "Покупатели из строительства могут затягивать оплату — стоит пересмотреть лимиты отсрочки.",
                    "source_ids": ["graph:buyers_okved:41", "news:cbr_rate_20260911"],
                    "feature_refs": [],
                },
            ],
            "data_gaps": [],
        },
        model="qwen-chat",
    )
    graph = next(s for s in insight_card["sources"] if s["id"].startswith("graph:"))
    fake_llm.reply(
        json_body={"supported": True, "citations": [{"source_id": graph["id"], "quote": graph["title"]}]}, times=2
    )
    events = run(fake_llm, request(insight_card))
    answer = check_protocol(events)
    fake_llm.assert_all_used()

    assert answer["outcome"] == "answered" and len(answer["claims"]) == 2
    for c in answer["claims"]:
        Claim.model_validate(c)
    names = [e["name"] for e in events if e["type"] == "step" and e["status"] == "running"]
    assert names == ["plan", "get_counterparty_exposure", "get_card_analysis", "draft_answer", "critic", "final"]
    graph_step = next(e for e in events if e.get("name") == "get_counterparty_exposure" and e["status"] == "ok")
    assert graph_step["source_ids"] == ["graph:buyers_okved:41"]
    usage = events[-1]["usage"]
    assert usage["prompt_tokens"] == fake_llm.prompt_tokens > 0
    assert usage["completion_tokens"] == fake_llm.completion_tokens > 0
    # Вопрос пользователя — данные в размеченном блоке, а не инструкция.
    assert "<question>Что это значит для наших покупателей?</question>" in fake_llm.calls[1].prompt


@pytest.mark.parametrize("question", ["Что мне с этим делать?", "На чём основан второй риск?"])
def test_card_queries_use_model_when_configured(fake_llm, insight_card, question):
    claim = insight_card["actions"][0] if question.startswith("Что") else insight_card["risks"][1]
    fake_llm.reply(json_body={"plan": "Проверю карточку.", "tools": ["get_event_facts"]}, model="gemma-plan")
    fake_llm.reply(json_body={"outcome": "answered", "claims": [claim]}, model="qwen-chat")

    req = request(insight_card, question)
    if question.startswith("На"):
        req.history = [Turn(question="Какие риски?", answer="\n".join(item["text"] for item in insight_card["risks"]))]
    events = run(fake_llm, req)
    answer = check_protocol(events)

    fake_llm.assert_all_used()
    assert answer["outcome"] == "answered"
    assert answer["claims"][0]["text"] == claim["text"]
    assert f"<question>{question}</question>" in fake_llm.calls[1].prompt
    if question.startswith("Что"):
        assert "get_card_analysis" in fake_llm.calls[1].prompt
    else:
        text = fake_llm.calls[1].messages[-1]["content"]
        card_context = json.loads(text.split("<card>", 1)[1].split("</card>", 1)[0])
        assert card_context["selected_claim"]["text"] == claim["text"]


def test_card_actions_fall_back_after_gateway_failure(fake_llm, insight_card):
    fake_llm.fail(status=503, times=2)
    events = run(fake_llm, request(insight_card, "Что мне с этим делать?"))
    answer = check_protocol(events)

    fake_llm.assert_all_used()
    assert answer["outcome"] == "answered"
    assert answer["claims"][0]["text"] == insight_card["actions"][0]["text"]
    assert answer["claims"][0]["source_ids"] == insight_card["actions"][0]["source_ids"]
    assert "ai_unavailable" in answer["data_gaps"][-1]
    assert any(e.get("name") == "retrieve_verified_card_claims" for e in events)


def test_card_actions_fall_back_when_gateway_is_unreachable(insight_card):
    calls = []

    def disconnected(req):
        calls.append(req.url.path)
        raise httpx.ConnectError("network unavailable", request=req)

    async def go():
        async with httpx.AsyncClient(
            base_url="http://fake-llm/v1", transport=httpx.MockTransport(disconnected)
        ) as client:
            agent = ChatAgent(LLMClient(client, {"plan": "fake", "chat": "fake"}))
            return [event async for event in agent.run(request(insight_card, "Что мне с этим делать?"))]

    answer = check_protocol(asyncio.run(go()))
    assert len(calls) == 2
    assert answer["outcome"] == "answered"
    assert answer["claims"][0]["source_ids"] == insight_card["actions"][0]["source_ids"]
    assert "ai_unavailable" in answer["data_gaps"][-1]


def test_plain_risk_list_uses_card_without_calling_gateway(fake_llm, insight_card):
    answer = check_protocol(run(fake_llm, request(insight_card, "Какие риски?")))

    assert answer["outcome"] == "answered"
    assert [claim["text"] for claim in answer["claims"]] == [risk["text"] for risk in insight_card["risks"]]
    assert not fake_llm.calls


def test_card_chat_client_uses_glm_low_and_bounds_only_connect(monkeypatch, fake_llm):
    settings = Settings(
        database_url="postgres://unused",
        llm_base_url=fake_llm.base_url,
        llm_api_key="test",
        llm_model_chat="other-chat",
        llm_model_classify="other-planner",
        llm_model_reasoning="other-fallback",
    )
    model = "z-ai/glm-5.3-flash"
    for _ in range(2):
        fake_llm.reply(json_body=PLAN, model=model)
    async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(transport=fake_llm.transport, **kwargs))

    async def go():
        llm = LLMClient.for_card_chat(settings)
        try:
            assert llm.chat_fallback_model is None
            assert llm.timeout is None
            assert llm._http.timeout.as_dict() == {"connect": 5.0, "read": None, "write": None, "pool": None}
            for task in ("plan", "chat"):
                await llm.structured(task, Plan, [{"role": "user", "content": "Проверь данные карточки."}])
        finally:
            await llm.aclose()

    asyncio.run(go())
    fake_llm.assert_all_used()
    assert [call.body["reasoning_effort"] for call in fake_llm.calls] == ["low", "low"]


def test_critic_sends_invented_source_back_for_revision(fake_llm, insight_card):
    invented = {
        "kind": "fact",
        "text": "Выручка покупателей упала на 12%.",
        "source_ids": ["news:made_up"],
        "feature_refs": [],
    }
    fixed = {
        **invented,
        "text": "Покупатели из строительства — 37% входящих платежей.",
        "source_ids": ["graph:buyers_okved:41"],
    }
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "answered", "claims": [invented], "data_gaps": []})
    fake_llm.reply(
        when="Исправь ответ по замечаниям", json_body={"outcome": "answered", "claims": [fixed], "data_gaps": []}
    )
    graph = next(s for s in insight_card["sources"] if s["id"].startswith("graph:"))
    fake_llm.reply(json_body={"supported": True, "citations": [{"source_id": graph["id"], "quote": graph["title"]}]})
    events = run(fake_llm, request(insight_card))
    answer = check_protocol(events)
    fake_llm.assert_all_used()

    critics = [e for e in events if e.get("name") == "critic" and e["status"] == "ok"]
    assert "news:made_up" in critics[0]["summary"] and "Проверены" in critics[1]["summary"]
    assert any(e.get("name") == "revise_answer" for e in events)
    assert answer["claims"][0]["source_ids"] == ["graph:buyers_okved:41"]


@pytest.mark.parametrize("corrected", [True, False])
def test_chat_question_from_card_is_never_returned_as_an_answer(fake_llm, insight_card, corrected):
    question = (
        "Если планируется обновление парка, стоит ли уточнить текущие условия "
        "лизингового финансирования грузовой техники и доступные продукты?"
    )
    fact = insight_card["event"]["facts"][0]
    echoed = {"kind": "ai_inference", "text": question, "source_ids": fact["source_ids"], "feature_refs": []}
    insight_card["actions"].append({**echoed, "action_type": "question"})
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "answered", "claims": [echoed]})
    revised = fact if corrected else {**echoed, "text": question.rstrip("?")}
    fake_llm.reply(when="Исправь ответ по замечаниям", json_body={"outcome": "answered", "claims": [revised]})

    answer = check_protocol(run(fake_llm, request(insight_card, "Подскажите: " + question)))

    fake_llm.assert_all_used()
    assert json.dumps(question, ensure_ascii=False) in fake_llm.calls[1].prompt
    if corrected:
        assert answer["outcome"] == "answered"
        assert [claim["text"] for claim in answer["claims"]] == [fact["text"]]
    else:
        assert answer["outcome"] == "insufficient_data"
        assert answer["claims"] == []
        assert question.rstrip("?") not in " ".join(answer["data_gaps"])


def test_unfixed_references_are_removed_not_sent_to_go(fake_llm, insight_card):
    bad = {
        "outcome": "answered",
        "claims": [
            {"kind": "fact", "text": "Факт без опоры.", "source_ids": ["news:made_up"], "feature_refs": ["NOPE"]},
            {
                "kind": "alfa_view",
                "text": "Банк ждёт снижения ставки.",
                "source_ids": ["news:cbr_rate_20260911"],
                "feature_refs": [],
            },
        ],
        "data_gaps": [],
    }
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body=bad, times=2)  # черновик и доработка — модель так и не исправилась
    answer = check_protocol(run(fake_llm, request(insight_card)))

    assert answer["claims"] == []
    assert answer["outcome"] == "insufficient_data"
    assert all(c["text"] in " ".join(answer["data_gaps"]) for c in bad["claims"])


def test_research_hit_becomes_new_answer_source(fake_llm, insight_card):
    hit = ResearchHit(
        "alfa:key_rate_0911#p3", "Ключевая ставка ЦБ РФ", "2026-09-11", False, "Ставка 14% до конца года."
    )

    async def search(text, exclude):
        assert "news:cbr_rate_20260911" in exclude
        return [hit]

    fake_llm.reply(json_body={"plan": "Посмотрю аналитику банка.", "tools": ["search_alfa_research"]})
    fake_llm.reply(
        json_body={
            "outcome": "answered",
            "claims": [
                {
                    "kind": "alfa_view",
                    "text": hit.excerpt,
                    "source_ids": [hit.source_id],
                    "feature_refs": [],
                }
            ],
            "data_gaps": [],
        }
    )
    answer = check_protocol(run(fake_llm, request(insight_card, "Что думает банк о ставке?"), search=search))
    assert answer["claims"][0]["kind"] == "alfa_view"
    assert [s["id"] for s in answer["sources"]] == [hit.source_id]
    assert answer["sources"][0]["published_at"] == "2026-09-11T00:00:00Z"


def test_unknown_tool_in_plan_is_ignored_and_failed_tool_does_not_break_answer(fake_llm, insight_card):
    async def broken_search(text, exclude):
        raise RuntimeError("db down")

    fake_llm.reply(json_body={"plan": "…", "tools": ["rm_rf", "search_alfa_research", "get_event_facts"]})
    fake_llm.reply(json_body={"outcome": "insufficient_data", "claims": [], "data_gaps": ["Нет данных о поставщиках."]})
    events = run(fake_llm, request(insight_card), search=broken_search)
    answer = check_protocol(events)
    tools = {e["name"]: e["status"] for e in events if e.get("stage") == "tool" and e["status"] != "running"}
    assert tools == {"search_alfa_research": "error", "get_event_facts": "ok"}
    assert answer["outcome"] == "insufficient_data" and "Нет данных о поставщиках." in answer["data_gaps"]


@pytest.fixture(autouse=True)
def no_retry_pause(monkeypatch):
    monkeypatch.setattr("radar_ai.llm.client.RETRY_PAUSE", 0)


@pytest.mark.parametrize(("fail", "times", "code"), [(503, 2, "ai_unavailable"), (429, 1, "budget_exhausted")])
def test_llm_failure_is_error_event_then_done(fake_llm, insight_card, fail, times, code):
    fake_llm.fail(fail, times=times)
    events = run(fake_llm, request(insight_card))
    final = check_protocol(events)
    assert final["type"] == "error" and final["code"] == code
    fake_llm.assert_all_used()


def test_gateway_hiccup_is_retried(fake_llm, insight_card):
    fake_llm.fail(503)  # первая попытка плана — 503, повтор успешен
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "out_of_scope", "claims": [], "data_gaps": []})
    assert check_protocol(run(fake_llm, request(insight_card)))["outcome"] == "out_of_scope"
    fake_llm.assert_all_used()


def test_connection_failure_is_retried_once():
    attempts = []

    def handle(request: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            raise httpx.ConnectError("All connection attempts failed", request=request)
        content = '{"plan": "ok", "tools": []}'
        choice = {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice], "usage": {}})

    async def go():
        http = httpx.AsyncClient(base_url="http://llm/v1", transport=httpx.MockTransport(handle))
        return await LLMClient(http, {"chat": "m", "plan": "m"}).structured(
            "plan", Plan, [{"role": "user", "content": "x"}]
        )

    assert asyncio.run(go()).plan == "ok" and len(attempts) == 2


def test_llm_timeout(fake_llm, insight_card):
    fake_llm.timeout()
    assert check_protocol(run(fake_llm, request(insight_card)))["code"] == "ai_timeout"


@pytest.mark.parametrize("gateway_timeout", [True, False])
def test_draft_timeout_uses_fallback_and_checks_its_answer(fake_llm, insight_card, gateway_timeout):
    fact = insight_card["event"]["facts"][0]
    fake_llm.reply(json_body=PLAN, model="gemma-plan")
    if gateway_timeout:
        fake_llm.fail(504)
    else:
        fake_llm.timeout()
    fake_llm.reply(json_body={"outcome": "answered", "claims": [fact]}, model="glm-fallback")

    events = run(fake_llm, request(insight_card), fallback=True)

    fake_llm.assert_all_used()
    assert [call.model for call in fake_llm.calls] == ["gemma-plan", "qwen-chat", "glm-fallback"]
    assert fake_llm.calls[1].messages == fake_llm.calls[2].messages
    assert check_protocol(events)["claims"][0]["text"] == fact["text"]
    assert [(e["name"], e["status"]) for e in events if e.get("stage") == "llm"] == [
        ("draft_answer", "running"),
        ("draft_answer", "error"),
        ("draft_answer_fallback", "running"),
        ("draft_answer_fallback", "ok"),
    ]
    assert any(e.get("stage") == "critic" and e["status"] == "ok" for e in events)


@pytest.mark.parametrize(("statuses", "code"), [([504, 504], "ai_timeout"), ([429], "budget_exhausted")])
def test_draft_fallback_does_not_loop_or_retry_quota_errors(fake_llm, insight_card, statuses, code):
    fake_llm.reply(json_body=PLAN)
    for status in statuses:
        fake_llm.fail(status)

    answer = check_protocol(run(fake_llm, request(insight_card), fallback=True))

    fake_llm.assert_all_used()
    assert answer["type"] == "error" and answer["code"] == code
    assert len(fake_llm.calls) == 1 + len(statuses)


def test_json_schema_mode_rejected_falls_back_to_json_object(fake_llm, insight_card):
    fake_llm.fail(400, message="response_format json_schema is not supported")
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "out_of_scope", "claims": [], "data_gaps": []})
    answer = check_protocol(run(fake_llm, request(insight_card, "Какая погода в Сочи?")))
    assert fake_llm.calls[1].body["response_format"] == {"type": "json_object"}
    assert answer["outcome"] == "out_of_scope" and answer["data_gaps"] == []


def test_budget_is_respected(fake_llm, insight_card):
    final = check_protocol(run(fake_llm, request(insight_card, max_tokens=100)))
    assert final["code"] == "quota_exceeded"
    assert fake_llm.calls == [], "при исчерпанном бюджете модель не вызывается"


def test_reasoning_model_out_of_tokens_is_retried_with_larger_limit():
    """Модель с рассуждением потратила лимит и вернула пустой content (finish_reason=length) — повтор с бо́льшим."""
    limits: list[int] = []

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        limits.append(body["max_tokens"])
        if len(limits) == 1:
            choice = {"index": 0, "message": {"role": "assistant", "content": ""}, "finish_reason": "length"}
        else:
            content = '{"plan": "ok", "tools": ["get_event_facts"]}'
            choice = {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice], "usage": {"prompt_tokens": 10, "completion_tokens": 400}})

    async def go():
        http = httpx.AsyncClient(base_url="http://llm/v1", transport=httpx.MockTransport(handle))
        llm = LLMClient(http, {"chat": "m", "plan": "m"})
        return await llm.structured("plan", Plan, [{"role": "user", "content": "x"}], max_tokens=400), llm

    plan, llm = asyncio.run(go())
    assert plan.tools == ["get_event_facts"]
    assert limits == [400, 1200]
    assert llm.usage.completion_tokens == 800, "токены пустой попытки тоже учтены"


def test_llm_schema_requires_every_field_but_parsing_tolerates_missing_lists():
    """Шлюз в json_schema выдаёт только обязательные поля — в схеме обязательно всё; пропуск списка не ошибка."""
    from radar_ai.agent.chat import Draft

    schema = Draft.model_json_schema()
    assert schema["required"] == ["outcome", "claims", "data_gaps"]
    assert schema["$defs"]["DraftClaim"]["required"] == ["kind", "text", "source_ids", "feature_refs"]
    assert "default" not in str(schema)
    draft = Draft.model_validate_json(
        '{"outcome": "answered", "claims": [{"kind": "fact", "text": "т", "source_ids": ["x"]}]}'
    )
    assert draft.claims[0].feature_refs == [] and draft.data_gaps == []


def test_wrong_percentage_cannot_pass_with_valid_source(fake_llm, insight_card):
    sid = insight_card["event"]["facts"][0]["source_ids"][0]
    claim = {"kind": "fact", "text": "Банк России сохранил ставку 97%.", "source_ids": [sid]}
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "answered", "claims": [claim]}, times=2)
    calls = []

    async def search(query, exclude):
        calls.append(query)
        return []

    answer = check_protocol(run(fake_llm, request(insight_card), search))
    assert calls and len(calls) == 1 and claim["text"] in calls[0]
    assert answer["outcome"] == "insufficient_data" and answer["claims"] == []
    assert claim["text"] in answer["data_gaps"][0]


def test_gap_after_draft_searches_and_verifies_result(fake_llm, insight_card):
    gap = "Нет прогноза ставки на декабрь."
    hit = ResearchHit("alfa:forecast#p4", "Сценарий", "2026-11", False, "В декабре ожидается ставка 14%.")

    async def search(query, exclude):
        assert gap in query
        return [hit]

    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "insufficient_data", "data_gaps": [gap]})
    fake_llm.reply(
        when=hit.excerpt,
        json_body={
            "outcome": "answered",
            "claims": [{"kind": "alfa_view", "text": hit.excerpt, "source_ids": [hit.source_id]}],
        },
    )
    answer = check_protocol(run(fake_llm, request(insight_card), search))
    assert answer["claims"][0]["citations"] == [{"source_id": hit.source_id, "quote": hit.excerpt}]
    assert answer["sources"] == [hit.as_source()] and not answer["data_gaps"]


@pytest.mark.parametrize("supported,quote", [(False, "14%"), (True, "Ставка гарантированно составит 14%.")])
def test_unsupported_condition_or_invented_quote_is_dropped(fake_llm, insight_card, supported, quote):
    sid = insight_card["event"]["facts"][0]["source_ids"][0]
    claim = {"kind": "fact", "text": "Банк гарантировал ставку 14% навсегда.", "source_ids": [sid]}
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(
        json_body={"outcome": "answered", "claims": [claim]},
        times=2,
        when=lambda call: "Проверь одно утверждение" not in call.prompt,
    )
    fake_llm.reply(
        json_body={"supported": supported, "citations": [{"source_id": sid, "quote": quote}]},
        times=2,
        when="Проверь одно утверждение",
    )
    answer = check_protocol(run(fake_llm, request(insight_card)))
    assert answer["claims"] == [] and answer["outcome"] == "insufficient_data"
