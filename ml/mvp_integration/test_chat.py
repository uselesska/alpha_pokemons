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
    "claims": [
        {
            "kind": "ai_inference",
            "text": "Кредиты с плавающей ставкой останутся дорогими.",
            "source_ids": ["profile:CL_PRODUCT_LOA_MARK"],
            "feature_refs": ["CL_PRODUCT_LOA_MARK"],
        }
    ],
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


def scripted(*replies, messages=None):
    """OpenAI-compatible responses in order; an int is an HTTP error status."""
    queue = list(replies)

    def handle(req):
        if messages is not None:
            messages.append(json.loads(req.content)["messages"])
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

    def factory(_settings):
        http = httpx.AsyncClient(
            base_url="http://fake-llm/v1", transport=httpx.MockTransport(handle)
        )
        return LLMClient(http, {"chat": "test-chat", "plan": "test-plan"})

    return factory


def unconfigured(_settings):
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
    events, trace = collect(monkeypatch, scripted(PLAN, DRAFT))
    answer = protocol(events)
    names = [e["name"] for e in events if e["type"] == "step" and e["status"] == "ok"]
    assert names == ["plan", "get_card_analysis", "draft_answer", "critic", "final"]
    assert answer["outcome"] == "answered"
    assert answer["claims"][0]["source_ids"] == ["profile:CL_PRODUCT_LOA_MARK"]
    assert events[-1]["usage"]["prompt_tokens"] == 20
    assert trace.outcome == "relevant" and trace.models["llm"] == "test-chat"
    assert sum(s["prompt_tokens"] for s in trace.steps) == 20


def test_without_llm_answers_from_verified_card_claims(monkeypatch):
    events, trace = collect(monkeypatch, unconfigured, "Какие риски?")
    answer = protocol(events)
    assert answer["outcome"] == "answered"
    assert [c["text"] for c in answer["claims"]] == [c["text"] for c in CARD["risks"]]
    assert "ai_not_configured" in answer["data_gaps"][-1]
    assert [s["name"] for s in trace.steps] == ["retrieve_verified_card_claims"]
    assert events[-1]["usage"]["prompt_tokens"] == 0


def test_llm_failure_mid_run_falls_back_without_error_event(monkeypatch):
    events, trace = collect(monkeypatch, scripted(PLAN, 500), "Какие риски?")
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
            monkeypatch, scripted(PLAN, DRAFT, messages=messages), "А почему?", [turn]
        )[0]
    )
    assert len(messages) == 2
    for prompt in messages:
        assert prompt[1:3] == [
            {"role": "user", "content": turn.question},
            {"role": "assistant", "content": turn.answer},
        ]
        assert "А почему?" in prompt[-1]["content"]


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
