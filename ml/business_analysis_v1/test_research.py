import json

import pytest

from .contracts import Draft
from .engine import build_context, run
from .research_ledger import Ledger
from .test_engine import cases


def test_global_restart_limit_and_unknown_spend(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    args = {
        "bucket": "smoke",
        "model": "test",
        "prompt_version": "test",
        "case_id": "test",
        "stage": "Analyst",
    }
    ledger = Ledger(path)
    with pytest.raises(ValueError, match="monetary"):
        ledger.reserve(run_id="blocked", **args)
    assert ledger.balance()["used"] == 0
    for i in range(8):
        attempt = Ledger(path).reserve(
            run_id=str(i), **args, monetary_control_verified=True
        )
    with pytest.raises(ValueError, match="exhausted"):
        Ledger(path).reserve(run_id="new-run", **args, monetary_control_verified=True)
    ledger.finish(attempt, status="timeout", reason="timeout")
    assert Ledger(path).balance()["used"] == 8
    assert Ledger(path).balance()["remaining"] == 92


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


def test_total_budget_across_runs(tmp_path):
    from .research_ledger import LIMITS

    path = tmp_path / "ledger.sqlite3"
    for bucket, limit in LIMITS.items():
        for index in range(limit):
            Ledger(path).reserve(
                run_id=f"{bucket}-{index}",
                bucket=bucket,
                model="test",
                prompt_version="test",
                case_id="test",
                stage="Critic",
                monetary_control_verified=True,
            )
    assert Ledger(path).balance()["used"] == 100
    assert Ledger(path).balance()["remaining"] == 0
    with pytest.raises(ValueError, match="exhausted"):
        Ledger(path).reserve(
            run_id="another-run",
            bucket="reserve",
            model="test",
            prompt_version="test",
            case_id="test",
            stage="Critic",
            monetary_control_verified=True,
        )


def test_explicit_unknown_cost_exception_is_not_renewed(tmp_path):
    path = tmp_path / "ledger.sqlite3"
    ledger = Ledger(path)
    args = {
        "run_id": "one",
        "bucket": "smoke",
        "model": "test",
        "prompt_version": "test",
        "case_id": "test",
        "stage": "Analyst",
    }
    ledger.authorize_two_unknown_cost_attempts()
    ledger.reserve(**args)
    ledger.reserve(**args)
    Ledger(path).authorize_two_unknown_cost_attempts()
    with pytest.raises(ValueError, match="monetary"):
        Ledger(path).reserve(**{**args, "run_id": "different"})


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
    from .live_smoke import main, smoke_client
    with smoke_client(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        assert client.get("https://example.test").status_code == 200
    with pytest.raises(SystemExit, match="monetary_control_unverified"):
        main()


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
