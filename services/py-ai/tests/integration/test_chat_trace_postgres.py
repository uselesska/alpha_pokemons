"""ChatTrace.save на настоящей схеме go-api: ограничения agent_traces, шаги и журнал аудита."""

import asyncio
import os
from pathlib import Path
from uuid import uuid4

import pytest

from radar_ai.llm.client import Usage
from radar_ai.storage.traces import ChatTrace

psycopg = pytest.importorskip("psycopg")


def run(coro):
    # Async psycopg не работает на ProactorEventLoop (Windows по умолчанию); в контейнере Linux это не важно.
    return asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)


@pytest.fixture
def trace_db():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL not configured")
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = "trace_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute("CREATE EXTENSION IF NOT EXISTS vector")
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
        try:
            with psycopg.connect(isolated, autocommit=True) as conn:
                migrations = Path(__file__).resolve().parents[4] / "services/go-api/migrations"
                for name in ("0003_auth", "0004_analyses", "0005_news", "0006_agent", "0007_audit"):
                    conn.execute((migrations / f"{name}.up.sql").read_text(encoding="utf-8"))
            yield isolated
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def step(seq, stage, name, status="ok", sources=(), refs=()):
    return {
        "type": "step",
        "seq": seq,
        "stage": stage,
        "name": name,
        "status": status,
        "summary": f"итог {name}",
        "source_ids": list(sources),
        "feature_refs": list(refs),
        "duration_ms": 12,
    }


def trace_with(usage: Usage) -> ChatTrace:
    return ChatTrace(
        request_id="req_1",
        user_id="usr_1",
        company_id="U_9000001",
        role="cfo",
        insight_id="ins_u9000001_key_rate",
        usage=lambda: usage,
        models={"plan": "gemma-plan", "llm": "qwen-chat"},
    )


def test_completed_trace_with_steps_and_audit(trace_db):
    usage = Usage()
    trace = trace_with(usage)
    usage.prompt_tokens, usage.completion_tokens = 100, 20
    trace.observe(step(1, "plan", "plan"))
    trace.observe(step(2, "tool", "get_card_analysis", sources=["news:cbr"], refs=["profile:loans"]))
    usage.prompt_tokens, usage.completion_tokens = 400, 90
    trace.observe(step(3, "llm", "draft_answer"))
    trace.observe({"type": "answer", "outcome": "answered", "claims": [], "sources": [], "data_gaps": []})

    assert run(trace.save(trace_db)) == trace.trace_id
    with psycopg.connect(trace_db) as conn:
        row = conn.execute(
            "SELECT status, outcome, plan, steps_count, prompt_tokens, completion_tokens, user_id FROM agent_traces"
        ).fetchone()
        steps = conn.execute(
            "SELECT seq, stage, model, prompt_tokens, source_ids, feature_refs FROM agent_trace_steps ORDER BY seq"
        ).fetchall()
        audit = conn.execute("SELECT kind, action, model, prompt_tokens FROM audit_events ORDER BY id").fetchall()
    assert row == ("completed", "relevant", ["итог plan"], 3, 400, 90, "usr_1")
    assert steps == [
        (1, "plan", "gemma-plan", 100, [], []),
        (2, "tool", None, 0, ["news:cbr"], ["profile:loans"]),
        (3, "llm", "qwen-chat", 300, [], []),
    ]
    assert audit == [
        ("llm_call", "plan", "gemma-plan", 100),
        ("tool_call", "get_card_analysis", None, None),
        ("llm_call", "draft_answer", "qwen-chat", 300),
    ]


def test_failed_trace_keeps_tokens_for_quota(trace_db):
    usage = Usage(prompt_tokens=50, completion_tokens=5)
    trace = trace_with(usage)
    trace.observe(step(1, "plan", "plan", status="error"))
    trace.error = "client_closed"

    assert run(trace.save(trace_db)) == trace.trace_id
    with psycopg.connect(trace_db) as conn:
        row = conn.execute("SELECT status, outcome, error, prompt_tokens, finished_at IS NOT NULL FROM agent_traces")
        assert row.fetchone() == ("failed", None, "client_closed", 50, True)


def test_unavailable_database_returns_no_trace_id():
    trace = trace_with(Usage())
    assert run(trace.save("postgres://nobody@127.0.0.1:1/none?connect_timeout=1")) is None
