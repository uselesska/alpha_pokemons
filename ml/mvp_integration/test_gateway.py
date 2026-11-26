"""Env gateway: ledger reservation, usage for traces, cap and model renaming."""

import json
import sqlite3

import httpx
import pytest

from ml.mvp_integration.gateway import GatewayRunner, used_requests
from ml.semantic_feed_v1 import rule_recheck

BODY = {"model": "z-ai/glm-5.3-flash", "messages": [{"role": "user", "content": "x"}]}


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://gateway.test/v1/")
    monkeypatch.setenv("LLM_API_KEY", "test-only")
    monkeypatch.setenv("ML_RUN_ID", "test-run")
    monkeypatch.setenv("ML_MAX_LIVE_REQUESTS", "2")


def runner(tmp_path, handler):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GatewayRunner(client=client, ledger=tmp_path / "ledger.sqlite3")


def rows(tmp_path):
    with sqlite3.connect(tmp_path / "ledger.sqlite3") as db:
        return db.execute(
            "SELECT run_id,case_id,status,usage FROM attempts ORDER BY id"
        ).fetchall()


def ok(request):
    assert str(request.url) == "http://gateway.test/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-only"
    body = json.loads(request.content)
    return httpx.Response(
        200,
        json={
            "model": body["model"],
            "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 2},
        },
    )


def test_success_is_recorded_with_usage(env, tmp_path):
    assert runner(tmp_path, ok).complete(BODY, "case1") == "{}"
    run, case, status, usage = rows(tmp_path)[0]
    assert (run, case, status) == ("test-run", "case1", "ok")
    assert json.loads(usage) == {"prompt_tokens": 7, "completion_tokens": 2}


def test_gateway_error_is_recorded_but_not_counted(env, tmp_path):
    for _ in range(3):
        with pytest.raises(ValueError, match="gateway_http_error"):
            runner(tmp_path, lambda _: httpx.Response(502)).complete(BODY, "case1")
    assert [r[2] for r in rows(tmp_path)] == ["http_error"] * 3
    assert used_requests(tmp_path / "ledger.sqlite3") == 0


def test_cap_counts_every_dispatch(env, tmp_path):
    gateway = runner(tmp_path, ok)
    gateway.complete(BODY, "a")
    gateway.complete(BODY, "b")
    with pytest.raises(ValueError, match="semantic_attempt_limit"):
        gateway.complete(BODY, "c")
    assert len(rows(tmp_path)) == 2


def test_model_can_be_renamed_for_the_gateway(env, tmp_path, monkeypatch):
    monkeypatch.setenv("ML_LLM_MODEL", "glm-5.3-flash")
    seen = []

    def handler(request):
        seen.append(json.loads(request.content)["model"])
        return ok(request)

    runner(tmp_path, handler).complete(BODY, "case1")
    assert seen == ["glm-5.3-flash"] and BODY["model"] == "z-ai/glm-5.3-flash"


def test_rule_recheck_uses_deepseek_with_a_separate_ledger_stage(
    env, tmp_path, monkeypatch
):
    monkeypatch.setenv("ML_LLM_MODEL", "glm-5.3-flash")
    monkeypatch.setenv("ML_DISCOVERY_LLM_MODE", "low_20k")
    monkeypatch.setenv("ML_SEMANTIC_RULE_RECHECK", "1")
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["model"])
        return ok(request)

    gateway = runner(tmp_path, handler)
    review = {
        "model": rule_recheck.MODEL,
        "messages": [
            {"role": "system", "content": rule_recheck.INSTRUCTION},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "rule_recheck": {
                            "version": rule_recheck.VERSION,
                            "reason": "initial_semantic_rejection",
                            "initial_decision": "no_match",
                        }
                    }
                ),
            },
        ],
        "response_format": {"json_schema": {"name": "semantic_decision"}},
    }
    gateway.complete(BODY, "primary")
    gateway.complete(review, "secondary")
    assert sent == ["glm-5.3-flash", rule_recheck.MODEL]
    with sqlite3.connect(tmp_path / "ledger.sqlite3") as db:
        assert db.execute(
            "SELECT model, stage FROM attempts ORDER BY id"
        ).fetchall() == [
            ("glm-5.3-flash", "Analyst"),
            (rule_recheck.MODEL, "SemanticRuleRecheck"),
        ]


def test_requires_configuration(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    with pytest.raises(ValueError, match="gateway_not_configured"):
        runner(tmp_path, ok)


def test_deadline_is_checked_again_after_runner_created(env, tmp_path, monkeypatch):
    monkeypatch.setenv("ML_LIVE_STOP_AT", "2999-01-01T00:00:00+00:00")
    calls = []
    gateway = runner(tmp_path, lambda r: calls.append(r) or ok(r))
    monkeypatch.setenv("ML_LIVE_STOP_AT", "2000-01-01T00:00:00+00:00")
    with pytest.raises(ValueError, match="semantic_attempt_limit"):
        gateway.complete(BODY, "after-deadline")
    assert calls == [] and rows(tmp_path) == []


def test_deadline_must_include_timezone(env, monkeypatch):
    from ml.mvp_integration.gateway import max_requests

    monkeypatch.setenv("ML_LIVE_STOP_AT", "2026-11-25T03:00:00")
    with pytest.raises(ValueError, match="invalid_ML_LIVE_STOP_AT"):
        max_requests()
