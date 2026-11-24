import asyncio
import json

import httpx
import pytest
from pydantic import BaseModel

from radar_ai.llm import client
from radar_ai.llm.client import LLMClient, LLMError


class Reply(BaseModel):
    answer: str


def run(handler, *, timeout=1):
    async def complete():
        async with httpx.AsyncClient(base_url="https://llm.example", transport=httpx.MockTransport(handler)) as http:
            return await LLMClient(http, {"chat": "test"}, timeout=timeout).structured("chat", Reply, [])

    return asyncio.run(complete())


def test_total_attempts_include_gateway_retry_and_compatibility_fallback(monkeypatch):
    monkeypatch.setattr(client, "RETRY_PAUSE", 0)
    formats = []

    def handler(request):
        formats.append(json.loads(request.content)["response_format"]["type"])
        if len(formats) == 1:
            return httpx.Response(503)
        if len(formats) == 2:
            return httpx.Response(400)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    with pytest.raises(LLMError) as error:
        run(handler)
    assert error.value.code == "ai_invalid_response"
    assert formats == ["json_schema", "json_schema", "json_object"]


@pytest.mark.parametrize(("status", "code"), [(429, "budget_exhausted"), (504, "ai_timeout")])
def test_gateway_errors_with_uncertain_or_exhausted_budget_are_not_retried(status, code):
    calls = 0

    def handler(_):
        nonlocal calls
        calls += 1
        return httpx.Response(status)

    with pytest.raises(LLMError) as error:
        run(handler)
    assert error.value.code == code
    assert calls == 1


def test_deadline_cancels_an_inflight_request_without_retry():
    calls = 0

    async def handler(_):
        nonlocal calls
        calls += 1
        await asyncio.sleep(10)
        pytest.fail("request was not cancelled")

    with pytest.raises(LLMError) as error:
        run(handler, timeout=0.03)
    assert error.value.code == "ai_timeout"
    assert calls == 1
