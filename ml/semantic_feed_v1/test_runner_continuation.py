"""Offline checks for the explicitly authorized sequential pilot."""

import json
import sqlite3

import httpx
import pytest

from ml.event_corpus_v1.locking import writer_lock

from .runner import ControlledRunner
from .semantic import MODEL


def pilot(tmp_path, *, balances=(200, 190), outcome="ok", **kwargs):
    balances = iter(balances)
    calls = []

    def dispatch(req):
        calls.append(req)
        if req.method == "GET":
            balance = next(balances)
            if balance == "unavailable":
                return httpx.Response(503)
            remaining, reset = (
                balance if isinstance(balance, tuple) else (balance, "day")
            )
            return httpx.Response(
                200,
                json={
                    "info": {
                        "spend": 500 - remaining,
                        "max_budget": 500,
                        "budget_reset_at": reset,
                        "models": [MODEL],
                    }
                },
            )
        if outcome == "timeout":
            raise httpx.ReadTimeout("test")
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}],
                "usage": {
                    "total_tokens": 17,
                    "completion_tokens_details": {"reasoning_tokens": 9},
                },
            },
        )

    active = ControlledRunner(
        client=httpx.Client(transport=httpx.MockTransport(dispatch)),
        key="test-secret",
        ledger=tmp_path / "ledger.sqlite3",
        output=tmp_path / "run",
        live=True,
        sequential_pilot=True,
        **kwargs,
    )
    return active, calls


def test_authorized_unknown_price_and_absent_limit_are_logged(tmp_path):
    active, calls = pilot(tmp_path)
    body = {"model": MODEL, "messages": [], "reasoning_effort": "high"}
    with pytest.raises(ValueError, match="reasoning_setting_unverified"):
        active.complete(body, "probe")
    assert calls == []
    assert active.complete(body, "probe", contract_probe=True) == "{}"
    assert [r.method for r in calls] == ["GET", "POST", "GET"]
    assert json.loads(calls[1].content) == body
    record = json.loads(next(active.output.glob("*-result.json")).read_text())
    assert record["cost_upper_bound"] is None
    assert record["actual_cost"] is None
    assert record["request"] == body and record["contract_probe"] is True
    assert record["usage"]["completion_tokens_details"]["reasoning_tokens"] == 9
    assert record["gateway_budget_before"]["spend"] == 300
    assert record["gateway_budget_after"]["spend"] == 310
    assert active.telemetry()["cost_upper_bound"] is None
    assert active.telemetry()["unknown_cost_attempts"] == 1
    with sqlite3.connect(active.ledger.path) as db:
        row = db.execute("SELECT status,usage,cost_rub FROM attempts").fetchone()
    assert row[0] == "ok" and json.loads(row[1])["total_tokens"] == 17
    assert row[2] is None
    # A successful probe does not silently assert provider reasoning semantics.
    with pytest.raises(ValueError, match="reasoning_setting_unverified"):
        active.complete(body, "normal")


@pytest.mark.parametrize("balance", [70, "unavailable", (200, None)])
def test_pilot_stops_before_dispatch_without_valid_balance(tmp_path, balance):
    active, calls = pilot(tmp_path, balances=(balance,))
    with pytest.raises(ValueError):
        active.complete({"model": MODEL}, "pair")
    assert active.stopped and [r.method for r in calls] == ["GET"]


@pytest.mark.parametrize("after", [70, "unavailable", (190, "new-day")])
def test_pilot_stops_after_floor_missing_balance_or_reset(tmp_path, after):
    active, calls = pilot(tmp_path, balances=(200, after))
    if after == 70:
        active.complete({"model": MODEL}, "pair")
    else:
        with pytest.raises(ValueError, match="gateway_balance_unavailable"):
            active.complete({"model": MODEL}, "pair")
    assert active.stopped
    assert next(active.output.glob("*-result.json")).exists()
    with pytest.raises(ValueError, match="semantic_runner_stopped"):
        active.complete({"model": MODEL}, "next")
    assert [r.method for r in calls] == ["GET", "POST", "GET"]


def test_pilot_timeout_is_counted_without_retry_and_lock_blocks(tmp_path):
    active, calls = pilot(tmp_path, outcome="timeout")
    with writer_lock(active.lock), pytest.raises(ValueError, match="another_writer"):
        active.complete({"model": MODEL}, "pair")
    assert calls == []
    with pytest.raises(ValueError, match="timeout"):
        active.complete({"model": MODEL}, "pair")
    assert [r.method for r in calls] == ["GET", "POST", "GET"]
    assert active.ledger.balance()["used"] == 1
    assert active.telemetry()["unknown_spent"] == 1


def test_pilot_metadata_does_not_invent_reasoning_support_or_pricing(tmp_path):
    active, _ = pilot(tmp_path)
    calls = []

    def metadata(req):
        calls.append(req)
        payload = (
            {"data": [{"id": MODEL}]}
            if req.url.path == "/v1/models"
            else {"data": []}
            if req.url.path == "/model/info"
            else {"info": {"budget_reset_at": "day"}}
        )
        return httpx.Response(200, json=payload)

    active.gateway.client = httpx.Client(transport=httpx.MockTransport(metadata))
    with pytest.raises(ValueError, match="reasoning_setting_unverified"):
        active.preflight(reasoning_effort="high", max_tokens=None)
    safe = active.preflight(
        reasoning_effort="high", max_tokens=None, contract_probe=True
    )
    assert safe["models"] == [{"id": MODEL}]
    assert active.supported_reasoning == ()
    assert active.budget_unit is None
    assert all(req.method == "GET" for req in calls) and len(calls) == 3


@pytest.mark.parametrize("outcome", ["ok", "timeout"])
def test_pilot_does_not_redispatch_a_previously_attempted_pair(tmp_path, outcome):
    active, calls = pilot(tmp_path, outcome=outcome)
    if outcome == "ok":
        active.complete({"model": MODEL}, "pair")
    else:
        with pytest.raises(ValueError, match="timeout"):
            active.complete({"model": MODEL}, "pair")
    assert sum(req.method == "POST" for req in calls) == 1
    resumed, resumed_calls = pilot(tmp_path, balances=(200, 190, 180))
    with pytest.raises(ValueError, match="semantic_pair_already_attempted"):
        resumed.complete({"model": MODEL}, "pair")
    assert all(req.method == "GET" for req in resumed_calls)
    assert resumed.ledger.balance()["used"] == 1
    # A separate stage may deliberately compare reasoning on the same input.
    resumed.output = tmp_path / "different-stage"
    resumed.output.mkdir()
    resumed.gateway.output = resumed.output
    resumed.complete({"model": MODEL}, "pair")
    assert sum(req.method == "POST" for req in resumed_calls) == 1


def test_reported_usage_cost_and_reasoning_tokens_keep_currency_unknown(tmp_path):
    active, _ = pilot(tmp_path)
    active.complete({"model": MODEL}, "pair")
    result_path = next(active.output.glob("*-result.json"))
    record = json.loads(result_path.read_text())
    record["usage"]["cost"] = 0.125
    result_path.write_text(json.dumps(record), encoding="utf-8")
    telemetry = active.telemetry()
    assert telemetry["reported_usage_cost"] == 0.125
    assert telemetry["reasoning_tokens"] == 9
    assert telemetry["cost_currency"] is None and telemetry["actual_cost"] is None
    record["usage"] = {
        "cost": float("inf"),
        "completion_tokens_details": {"reasoning_tokens": True},
    }
    result_path.write_text(json.dumps(record), encoding="utf-8")
    telemetry = active.telemetry()
    assert telemetry["reported_usage_cost"] == 0
    assert telemetry["reasoning_tokens"] == 0
