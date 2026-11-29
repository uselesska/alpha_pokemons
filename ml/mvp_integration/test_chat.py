"""Card questions: radar_ai agent with a scripted LLM, offline fallback and the recorded trace."""

import asyncio
import json
import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from radar_ai.config import Settings
from radar_ai.llm.client import LLMClient, LLMError
from radar_ai.storage.traces import ChatTrace

from ml.mvp_integration import http_api
from ml.mvp_integration.smoke import ROOT

CARD = json.loads(
    (ROOT / "contracts/fixtures/insights/U_9000001__key_rate.json").read_text(
        encoding="utf-8"
    )
)
PLAN = {"plan": "Проверю выводы карточки.", "tools": ["get_card_analysis"]}
DRAFT = {
    "outcome": "answered",
    "claims": [CARD["why_it_matters"][0]],
    "data_gaps": [],
}


def request(question="Что это значит для наших кредитов?"):
    return http_api.ChatRequest(
        request_id="req_1",
        user_id="usr_1",
        company_id=CARD["company_id"],
        role=CARD["role"],
        insight_id=CARD["id"],
        question=question,
        insight=CARD,
        profile=None,
        budget={"max_tokens": None},
    )


def scripted(*replies, messages=None, calls=None):
    """OpenAI-compatible responses in order; an int is an HTTP error status."""
    queue = list(replies)

    def handle(req):
        payload = json.loads(req.content)
        if messages is not None:
            messages.append(payload["messages"])
        if calls is not None:
            calls.append((payload["model"], payload["reasoning_effort"], payload["max_tokens"], req.extensions["timeout"]))
        reply = queue.pop(0)
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": {"message": "test"}})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": json.dumps(reply, ensure_ascii=False)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            },
        )

    def factory(_settings, *, timeout, reasoning_effort, single_model):
        http = httpx.AsyncClient(
            base_url="http://fake-llm/v1", transport=httpx.MockTransport(handle), timeout=timeout
        )
        return LLMClient(
            http, {"chat": single_model, "plan": single_model},
            timeout=timeout, reasoning_effort=reasoning_effort,
        )

    return factory


def unconfigured(_settings, **_options):
    raise LLMError("ai_not_configured", "test")


def collect(
    monkeypatch, factory, question="Что это значит для наших кредитов?", history=()
):
    monkeypatch.setattr(
        http_api, "get_settings", lambda: Settings(database_url="postgres://unused")
    )
    monkeypatch.setattr(http_api.LLMClient, "from_settings", staticmethod(factory))
    trace = ChatTrace("req_1", "usr_1", CARD["company_id"], CARD["role"], CARD["id"])

    async def go():
        wire = request(question).model_dump(mode="json")
        wire["history"] = [turn.model_dump() for turn in history]
        req = http_api.ChatRequest.model_validate_json(json.dumps(wire))
        return [e async for e in http_api.answer_events(req, CARD, trace)]

    return asyncio.run(go()), trace


def protocol(events):
    """Same order Go accepts: steps, exactly one answer, then done."""
    kinds = [e["type"] for e in events]
    assert kinds[-2:] == ["answer", "done"] and set(kinds[:-2]) == {"step"}
    return events[-2]


def test_agent_answers_with_plan_tools_and_critic(monkeypatch):
    calls = []
    events, trace = collect(monkeypatch, scripted(PLAN, DRAFT, calls=calls))
    answer = protocol(events)
    names = [e["name"] for e in events if e["type"] == "step" and e["status"] == "ok"]
    assert names == ["plan", "get_card_analysis", "draft_answer", "critic", "final"]
    assert answer["outcome"] == "answered"
    assert answer["claims"][0]["source_ids"] == DRAFT["claims"][0]["source_ids"]
    assert events[-1]["usage"]["prompt_tokens"] == 20
    model = "z-ai/glm-5.3-flash"
    assert trace.outcome == "relevant" and trace.models["llm"] == model
    assert trace.models["plan"] == model and "draft_answer_fallback" not in trace.models
    assert sum(s["prompt_tokens"] for s in trace.steps) == 20
    assert calls == [(model, "low", 20_000, dict.fromkeys(("connect", "read", "write", "pool")))] * 2


def test_without_llm_answers_from_verified_card_claims(monkeypatch):
    events, trace = collect(monkeypatch, unconfigured, "Какие риски?")
    answer = protocol(events)
    assert answer["outcome"] == "answered"
    assert [c["text"] for c in answer["claims"]] == [c["text"] for c in CARD["risks"]]
    assert answer["data_gaps"] == []
    assert [s["name"] for s in trace.steps] == ["retrieve_verified_card_claims"]
    assert events[-1]["usage"]["prompt_tokens"] == 0


def test_without_llm_answers_from_card_action_questions(monkeypatch):
    reference = CARD["why_it_matters"][0]
    monkeypatch.setitem(CARD, "actions", [
        {**reference, "action_type": "question",
         "text": "Если запланировано обновление парка, стоит ли запросить актуальные условия лизинга?"},
        {**reference, "action_type": "question",
         "text": "Следует ли оценить потребность в обновлении парка и сравнить лизинговые предложения?"},
    ])
    events, _ = collect(monkeypatch, unconfigured, "что мне с этим делать")
    answer = protocol(events)
    assert answer["outcome"] == "answered"
    assert answer["data_gaps"] == []
    assert [c["text"] for c in answer["claims"]] == [
        "Если запланировано обновление парка, стоит запросить актуальные условия лизинга.",
        "Стоит оценить потребность в обновлении парка и сравнить лизинговые предложения.",
    ]
    assert all(c["source_ids"] == reference["source_ids"] for c in answer["claims"])
    assert all(c["feature_refs"] == reference["feature_refs"] for c in answer["claims"])


def test_ask_about_specific_action_selects_only_that_action(monkeypatch):
    reference = CARD["why_it_matters"][0]
    question = "Следует ли оценить потребность в обновлении парка?"
    monkeypatch.setitem(CARD, "actions", [
        {**reference, "action_type": "step", "text": "Сверьте график платежей."},
        {**reference, "action_type": "question", "text": question},
    ])
    events, _ = collect(monkeypatch, unconfigured, question)
    answer = protocol(events)
    assert answer["outcome"] == "answered"
    assert [c["text"] for c in answer["claims"]] == [
        "Стоит оценить потребность в обновлении парка."
    ]
    assert answer["claims"][0]["source_ids"] == reference["source_ids"]


def test_what_to_do_reports_missing_actions(monkeypatch):
    monkeypatch.setitem(CARD, "actions", [])
    events, _ = collect(monkeypatch, unconfigured, "С чего начать?")
    answer = protocol(events)
    assert answer["outcome"] == "insufficient_data"
    assert answer["claims"] == []
    assert answer["data_gaps"] == [
        "В разделе «Что можно сделать» нет готовых действий или вопросов для проверки."
    ]


def test_llm_failure_mid_run_falls_back_without_error_event(monkeypatch):
    events, trace = collect(
        monkeypatch, scripted(PLAN, 500), "Какие риски связаны с рефинансированием?"
    )
    answer = protocol(events)
    failed = [e for e in events if e["type"] == "step" and e["status"] == "error"]
    assert [e["name"] for e in failed] == ["draft_answer"]
    fallback = events[-3]
    assert fallback["name"] == "retrieve_verified_card_claims"
    assert fallback["seq"] > failed[0]["seq"]
    assert "ai_unavailable" in answer["data_gaps"][-1]
    assert trace.error is None and trace.outcome == "relevant"
    assert events[-1]["usage"]["prompt_tokens"] == 10


@pytest.fixture
def trace_db(monkeypatch):
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is required")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = "chat_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
        try:
            with psycopg.connect(isolated, autocommit=True) as conn:
                for path in sorted(
                    (ROOT / "services/go-api/migrations").glob("*.up.sql")
                ):
                    conn.execute(path.read_text(encoding="utf-8"))
            monkeypatch.setenv("DATABASE_URL", isolated)
            yield isolated
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def test_endpoint_streams_answer_and_records_trace(trace_db, monkeypatch):
    import psycopg

    monkeypatch.setattr(http_api, "verified_card", lambda _request: CARD)
    monkeypatch.setattr(
        http_api, "get_settings", lambda: Settings(database_url=trace_db)
    )
    monkeypatch.setattr(
        http_api.LLMClient, "from_settings", staticmethod(scripted(PLAN, DRAFT))
    )
    body = request().model_dump(mode="json")
    # Async psycopg needs a selector loop; Windows defaults to Proactor.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(http_api.app, backend_options=options) as client:
        response = client.post("/agent/chat", json=body)
    assert response.status_code == 200
    events = [
        json.loads(line[5:])
        for line in response.text.splitlines()
        if line.startswith("data:")
    ]
    protocol(events)
    trace_id = events[-1]["trace_id"]
    assert trace_id and trace_id.startswith("tr_chat_")
    with psycopg.connect(trace_db) as conn:
        row = conn.execute(
            "SELECT purpose,status,outcome,user_id,prompt_tokens,steps_count FROM agent_traces WHERE id=%s",
            (trace_id,),
        ).fetchone()
        tools = conn.execute(
            "SELECT kind,action FROM audit_events WHERE trace_id=%s ORDER BY id",
            (trace_id,),
        ).fetchall()
    assert row == ("chat", "completed", "relevant", "usr_1", 20, 5)
    assert tools == [
        ("llm_call", "plan"),
        ("tool_call", "get_card_analysis"),
        ("llm_call", "draft_answer"),
    ]


def test_followup_delivers_previous_exchange_to_plan_and_answer(monkeypatch):
    first = protocol(collect(monkeypatch, scripted(PLAN, DRAFT))[0])
    turn = http_api.Turn(question=request().question, answer=first["claims"][0]["text"])
    messages = []
    protocol(
        collect(
            monkeypatch,
            scripted(PLAN, DRAFT, messages=messages),
            "Как это отразится на бюджете?",
            [turn],
        )[0]
    )
    assert len(messages) == 2
    for prompt in messages:
        assert prompt[1:3] == [
            {"role": "user", "content": turn.question},
            {"role": "assistant", "content": turn.answer},
        ]
        assert "Как это отразится на бюджете?" in prompt[-1]["content"]


def test_manual_reuse_checks_publication_time_and_author_when_provided():
    from datetime import datetime
    from types import SimpleNamespace

    news = SimpleNamespace(
        published_at="2026-11-01T09:00:00Z", date_guessed=False, author="Редакция"
    )
    assert http_api.same_publication(
        news, datetime.fromisoformat("2026-11-01T12:00:00+03:00"), "Редакция"
    )
    assert not http_api.same_publication(
        news, datetime.fromisoformat("2026-11-02T09:00:00Z"), ""
    )
    assert http_api.same_publication(news, None, "")
    assert not http_api.same_publication(
        news, datetime.fromisoformat(news.published_at), "Другая редакция"
    )


def test_second_risk_then_new_evidence_then_its_source(monkeypatch):
    from radar_ai.research.search import ResearchHit

    history = []

    def ask(question):
        answer = protocol(collect(monkeypatch, unconfigured, question, history)[0])
        history.append(
            http_api.Turn(
                question=question,
                answer="\n".join(c["text"] for c in answer["claims"]),
                snapshot=answer,
            )
        )
        return answer

    risks = ask("Какие риски для компании?")
    second = risks["claims"][1]
    assert ask("На чём основан второй риск?")["claims"] == [second]
    hit = ResearchHit(
        "alfa:debt#p7", "Расчёты покупателей", "2026-11", False, second["text"]
    )
    distractor = ResearchHit(
        "alfa:retail#p1", "Потребление", "2026-11", False, "Спрос вырос."
    )
    calls = []

    async def search(_db, query, exclude):
        calls.append((query, exclude))
        return [distractor, hit, hit]

    monkeypatch.setattr(http_api, "search_research", search)
    more = ask("Есть ли ещё подтверждения?")
    assert len(calls) == 1 and second["text"] in calls[0][0]
    assert risks["claims"][0]["text"] not in calls[0][0]
    assert all(sid in calls[0][1] for sid in second["source_ids"])
    assert more["outcome"] == "answered"
    assert more["sources"] == [hit.as_source()]
    assert more["claims"][0]["citations"][-1] == {
        "source_id": hit.source_id,
        "quote": hit.excerpt,
    }
    basis = ask("Откуда этот вывод?")
    assert (
        basis["claims"] == more["claims"]
        and basis["sources"][0]["bank_document"]["page"] == 7
    )
    again = ask("Есть ли ещё подтверждения?")
    assert hit.source_id in calls[-1][1]
    assert (
        again["outcome"] == "insufficient_data"
        and second["text"] in again["data_gaps"][-1]
    )


def test_ambiguous_and_legacy_followups(monkeypatch):
    text = "\n".join(c["text"] for c in reversed(CARD["risks"]))
    legacy = http_api.Turn(question="Какие риски?", answer=text)
    vague = protocol(
        collect(monkeypatch, unconfigured, "Откуда этот вывод?", [legacy])[0]
    )
    assert not vague["claims"] and "номер" in vague["data_gaps"][0]
    second = protocol(
        collect(monkeypatch, unconfigured, "На чём основан второй риск?", [legacy])[0]
    )
    assert second["claims"][0]["text"] == CARD["risks"][0]["text"]


def test_search_endpoint_restores_page_and_excludes_it_on_repeat(trace_db, monkeypatch):
    import psycopg

    risk = CARD["risks"][1]
    with psycopg.connect(trace_db) as conn:
        conn.execute("""INSERT INTO research_documents(id,file,title,published,pages)
                        VALUES ('payments','payments.pdf','Расчёты','2026-11',4)""")
        for chunk in range(4):
            conn.execute(
                """INSERT INTO research_chunks(document_id,page,chunk_no,content,extractor)
                            VALUES ('payments',4,%s,%s,'fixture')""",
                (chunk, risk["text"]),
            )
    monkeypatch.setattr(http_api, "verified_card", lambda _: CARD)
    monkeypatch.setattr(
        http_api, "get_settings", lambda: Settings(database_url=trace_db)
    )
    monkeypatch.setattr(http_api.LLMClient, "from_settings", staticmethod(unconfigured))
    history = []
    with TestClient(
        http_api.app, backend_options={"loop_factory": asyncio.SelectorEventLoop}
    ) as client:

        def ask(question):
            body = request(question).model_dump(mode="json")
            body["history"] = history[-4:]
            response = client.post("/agent/chat", json=body)
            response.raise_for_status()
            result = protocol(
                [
                    json.loads(line[5:])
                    for line in response.text.splitlines()
                    if line.startswith("data:")
                ]
            )
            history.append(
                {
                    "question": question,
                    "answer": "\n".join(c["text"] for c in result["claims"]),
                    "snapshot": result,
                }
            )
            return result

        ask("Какие риски?")
        ask("На чём основан второй риск?")
        found = ask("Есть ли ещё подтверждения?")
        assert found["outcome"] == "answered" and len(found["sources"]) == 1
        assert found["sources"][0]["bank_document"]["page"] == 4
        assert ask("Есть ли ещё подтверждения?")["outcome"] == "insufficient_data"


def test_clarifying_a_number_resumes_pending_search(monkeypatch):
    risks = protocol(collect(monkeypatch, unconfigured, "Какие риски?")[0])
    turns = [http_api.Turn(question="Какие риски?", answer="", snapshot=risks)]
    question = "Есть ли ещё подтверждения?"
    clarification = protocol(collect(monkeypatch, unconfigured, question, turns)[0])
    assert not clarification["claims"]
    turns.append(http_api.Turn(question=question, answer="", snapshot=clarification))
    queries = []

    async def search(_db, query, exclude):
        queries.append(query)
        return []

    monkeypatch.setattr(http_api, "search_research", search)
    result = protocol(collect(monkeypatch, unconfigured, "2", turns)[0])
    assert len(queries) == 1 and risks["claims"][1]["text"] in queries[0]
    assert result["outcome"] == "insufficient_data" and result["claims"] == [
        risks["claims"][1]
    ]
