"""Gateway metadata only: no inference, real keys or paid requests."""

import json

import httpx
import pytest

from ml.mvp_integration.budget import (
    BudgetRefreshBusy,
    gateway_budget,
    refresh_gateway_budget,
)


@pytest.fixture(autouse=True)
def gateway(monkeypatch, tmp_path):
    monkeypatch.setenv("ML_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("LLM_BASE_URL", "https://gateway.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "test-key-never-exposed")
    monkeypatch.delenv("LLM_BUDGET_INFO_URL", raising=False)


def respond(info, *, status=200):
    def handle(request):
        assert request.method == "GET"
        assert request.url == "https://gateway.test/key/info"
        assert request.headers["Authorization"] == "Bearer test-key-never-exposed"
        return httpx.Response(status, json={"info": info})

    return httpx.MockTransport(handle)


def test_balance_uses_gateway_amounts_and_redacts_other_key_metadata():
    result = gateway_budget(
        transport=respond(
            {
                "spend": 147.35,
                "max_budget": 600,
                "budget_reset_at": "2026-11-27T00:00:00+03:00",
                "key": "secret-upstream-key",
                "models": ["private-model-setting"],
            }
        )
    )
    assert result["state"] == "ready"
    assert result["remaining_rub"] == 452.65
    assert result["spent_rub"] == 147.35
    assert result["limit_rub"] == 600
    assert result["reset_at"] == "2026-11-27T00:00:00+03:00"
    assert result["checked_at"]
    assert "secret" not in json.dumps(result)
    assert "private-model" not in json.dumps(result)


@pytest.mark.parametrize("spent", [600, 601])
def test_exhaustion_never_shows_a_negative_balance(spent):
    result = gateway_budget(transport=respond({"spend": spent, "max_budget": 600}))
    assert result["state"] == "exhausted"
    assert result["remaining_rub"] == 0


def test_unlimited_is_distinct_from_missing_budget():
    result = gateway_budget(transport=respond({"spend": 10, "max_budget": None}))
    assert result["state"] == "unlimited"
    assert result["remaining_rub"] is None and result["spent_rub"] == 10


@pytest.mark.parametrize(
    "info",
    [
        {},
        {"spend": -1, "max_budget": 600},
        {"spend": True, "max_budget": 600},
        {"spend": "NaN", "max_budget": 600},
        {"spend": 2, "max_budget": "Infinity"},
        {"spend": 2, "max_budget": "1e9999"},
        {"spend": 2, "max_budget": 600, "currency": "USD"},
    ],
)
def test_unconfirmed_amounts_do_not_become_a_ruble_balance(info):
    result = gateway_budget(transport=respond(info))
    assert result["state"] == "unavailable"
    assert result["remaining_rub"] is None and result["checked_at"] is None


@pytest.mark.parametrize("status", [401, 403, 404, 429, 500])
def test_upstream_errors_are_sanitized(status):
    result = gateway_budget(transport=respond({"key": "secret"}, status=status))
    assert result["state"] == "unavailable"
    assert result["remaining_rub"] is None
    assert "secret" not in json.dumps(result)


def test_timeout_is_reported_without_a_fabricated_balance():
    def timeout(request):
        raise httpx.ReadTimeout("secret-upstream-details", request=request)

    result = gateway_budget(transport=httpx.MockTransport(timeout))
    assert result["state"] == "unavailable"
    assert "secret" not in json.dumps(result)


def test_not_configured_does_not_access_the_network(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY")
    assert gateway_budget()["state"] == "not_configured"


def test_redirects_and_foreign_overrides_never_receive_the_key(monkeypatch):
    calls = []

    def redirect(request):
        calls.append(request.url)
        return httpx.Response(302, headers={"Location": "https://other.test/key/info"})

    transport = httpx.MockTransport(redirect)
    assert gateway_budget(transport=transport)["state"] == "unavailable"
    assert len(calls) == 1
    monkeypatch.setenv("LLM_BUDGET_INFO_URL", "https://other.test/key/info")
    assert gateway_budget(transport=transport)["state"] == "unavailable"
    assert len(calls) == 1


def test_metadata_endpoint_can_be_configured_on_the_same_gateway(monkeypatch):
    monkeypatch.setenv("LLM_BUDGET_INFO_URL", "https://gateway.test/v1/key/info")

    def handle(request):
        assert request.url.path == "/v1/key/info"
        return httpx.Response(200, json={"info": {"spend": 5, "max_budget": 10}})

    assert gateway_budget(transport=httpx.MockTransport(handle))["remaining_rub"] == 5


def test_paid_refresh_reads_headers_and_free_reads_reuse_snapshot():
    calls = []

    def gateway_response(request):
        calls.append(request.method)
        if request.method == "GET":
            return httpx.Response(404)
        assert request.url == "https://gateway.test/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer test-key-never-exposed"
        body = json.loads(request.content)
        assert body["model"] == "google/gemma-4-26b-a4b-it"
        assert body["max_tokens"] == 8
        return httpx.Response(
            200,
            headers={
                "x-litellm-key-max-budget": "600",
                "x-litellm-key-spend": "301.98",
                "x-upstream-secret": "never-exposed",
            },
        )

    transport = httpx.MockTransport(gateway_response)
    result = refresh_gateway_budget(transport=transport)
    assert result["remaining_rub"] == 298.02
    assert "never-exposed" not in json.dumps(result)
    assert gateway_budget(transport=transport) == result
    with pytest.raises(BudgetRefreshBusy):
        refresh_gateway_budget(transport=transport)
    assert calls == ["POST", "GET"]


def test_uncertain_paid_attempt_is_not_retried():
    def gateway_timeout(request):
        raise httpx.ReadTimeout("unknown charge", request=request)

    transport = httpx.MockTransport(gateway_timeout)
    with pytest.raises(httpx.ReadTimeout):
        refresh_gateway_budget(transport=transport)
    with pytest.raises(BudgetRefreshBusy):
        refresh_gateway_budget(transport=transport)
