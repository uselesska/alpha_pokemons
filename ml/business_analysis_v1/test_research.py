import json

import pytest

from .contracts import Draft
from .engine import build_context, run
from .research_ledger import Ledger
from .test_engine import cases


def test_gateway_threshold_and_no_count_ceiling(tmp_path):
    ledger = Ledger(tmp_path / "ledger.sqlite3")
    args = {
        "run_id": "test",
        "bucket": "analyst",
        "model": "test",
        "prompt_version": "test",
        "case_id": "test",
        "stage": "Analyst",
    }
    for remaining in (None, 70, 69, float("nan"), float("inf")):
        with pytest.raises(ValueError, match="gateway"):
            ledger.reserve(**args, gateway_remaining=remaining)
    for _ in range(101):
        ledger.reserve(**args, gateway_remaining=71)
    assert Ledger(ledger.path).balance()["used"] == 101


def test_recorded_review_cannot_approve_empty_analysis():
    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    empty = Draft(
        **{
            key: []
            for key in (
                "confirmed_facts",
                "personalized_conclusions",
                "consequences",
                "risks",
                "opportunities",
                "actions",
                "bank_view",
                "assumptions",
            )
        },
        mechanism=[
            {
                "text": "X",
                "evidence_ids": [context.facts[0].id],
                "feature_ids": [context.company_features[0].id],
                "status": "hypothesis",
            }
        ],
        data_gaps=context.data_gaps,
    )
    replies = iter(
        [
            empty.model_dump_json(),
            json.dumps({"findings": [], "decision": "accept_for_review"}),
        ]
    )
    trace = run(context, lambda request: next(replies))
    assert trace["verification_status"] == "revise"
    assert trace["deterministic_findings"]


def test_gate_stops_before_critic():
    from .test_engine import stub

    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    draft = stub(context)
    draft.mechanism = []
    calls = []

    def complete(body):
        calls.append(body)
        assert len(calls) == 1, "Critic must not run after blocking findings"
        return draft.model_dump_json()

    trace = run(context, complete)
    assert trace["verification_status"] == "revise"
    assert trace["critic"] is None
    assert trace["semantic_review"] is None
    assert trace["checks"]["semantic"] == "skipped_deterministic_errors"
    assert trace["deterministic_findings"]


def test_smoke_transport_and_budget_stop():
    import httpx

    from .live_smoke import smoke_client

    with smoke_client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200))
    ) as client:
        assert client.get("https://example.test").status_code == 200


def test_smoke_client_preserves_environment_proxy(monkeypatch):
    from .live_smoke import smoke_client

    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:10809")
    monkeypatch.setenv("NO_PROXY", "")
    with smoke_client() as client:
        assert any(transport is not None for transport in client._mounts.values())


def test_structural_error_stops_before_critic():
    from pydantic import ValidationError

    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    calls = []

    def complete(body):
        calls.append(body)
        return "{}"

    with pytest.raises(ValidationError):
        run(context, complete)
    assert len(calls) == 1


def test_live_checks_balance_after_timeout_and_stops(tmp_path):
    import httpx

    from .engine import request
    from .live_smoke import Live, smoke_client

    calls = []

    def handler(req):
        calls.append(req.method)
        if req.method == "GET":
            return httpx.Response(
                200,
                json={
                    "info": {"spend": 0 if len(calls) == 1 else 431, "max_budget": 500}
                },
            )
        raise httpx.ReadTimeout("timeout")

    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    with smoke_client(transport=httpx.MockTransport(handler)) as client:
        live = Live(client, "test", Ledger(tmp_path / "ledger.sqlite3"), tmp_path)
        with pytest.raises(ValueError, match="timeout"):
            live.complete(request("analysis", context), "test")
        with pytest.raises(ValueError, match="stopped"):
            live.complete(request("analysis", context), "test")
    assert calls == ["GET", "POST", "GET"]
    assert live.ledger.balance()["used"] == 1


def test_live_replay_preserves_evidence_and_ledger(tmp_path):
    from .replay_live import replay
    from .test_engine import stub

    directory = tmp_path / "run"
    directory.mkdir()
    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    draft = stub(context)
    draft.mechanism = []
    body_response = draft.model_dump_json()
    trace = run(context, lambda body: body_response)
    (directory / "quality-01.json").write_text(json.dumps(trace), encoding="utf-8")
    ledger = Ledger(tmp_path / "ledger.sqlite3")
    aid = ledger.reserve(
        run_id="run",
        bucket="analyst",
        model="test",
        prompt_version="test",
        case_id="quality-01",
        stage="Analyst",
        gateway_remaining=500,
    )
    record = {
        "attempt_id": aid,
        "case_id": "quality-01",
        "status": "ok",
        "response": body_response,
        "request": trace["analysis"]["request"],
    }
    (directory / "attempt-0001.json").write_text(json.dumps(record), encoding="utf-8")
    result = replay(directory)
    assert result["ledger_matches"] and result["cases"][0]["evidence_equal"]


@pytest.mark.parametrize(
    "info",
    [
        {"spend": 430, "max_budget": 500},
        {"spend": None, "max_budget": 500},
        {"spend": "invalid", "max_budget": 500},
    ],
)
def test_live_fail_closed_before_dispatch(tmp_path, info):
    import httpx

    from .engine import request
    from .live_smoke import Live, smoke_client

    calls = []

    def handler(req):
        calls.append(req.method)
        return httpx.Response(200, json={"info": info})

    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    with smoke_client(transport=httpx.MockTransport(handler)) as client:
        live = Live(client, "test", Ledger(tmp_path / "ledger.sqlite3"), tmp_path)
        with pytest.raises(ValueError, match="gateway"):
            live.complete(request("analysis", context), "test")
    assert calls == ["GET"] and live.ledger.balance()["used"] == 0
