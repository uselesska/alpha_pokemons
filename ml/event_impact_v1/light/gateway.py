"""Explicitly opt-in single-attempt gateway. No live CLI or inherited night flags."""

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from .engine import request_identity
from .guided import response_format
from .journal import LightBlocked


@dataclass(frozen=True)
class Receipt:
    response: object
    ref: str
    dispatched: bool = False


def provider_content(data):
    try:
        choice = data["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise LightBlocked("provider_incomplete_response", "failed")
        content = choice["message"]["content"]
        if not isinstance(content, str):
            raise LightBlocked("provider_non_text_response", "failed")
        return content
    except (KeyError, IndexError, TypeError):
        raise LightBlocked("invalid_provider_envelope", "failed") from None


class LiveGateway:
    def __init__(
        self, journal, *, base_url, key_file, policy, enabled=False, transport=None
    ):
        self.journal, self.base_url, self.key_file = (
            journal,
            base_url.rstrip("/"),
            key_file,
        )
        self.policy, self.enabled, self.transport = policy, enabled, transport

    def __call__(self, request):
        if not self.enabled:
            raise LightBlocked("live_disabled", "disabled")
        self.policy.validate()
        parsed = urlsplit(self.base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("invalid_https_gateway")
        if (
            request["execution_mode"] != "live"
            or request["provider_id"] != self.base_url
        ):
            raise ValueError("provider_or_execution_mode_mismatch")
        if request_identity(request) != request["request_key"]:
            raise ValueError("request_integrity_error")
        old = self.journal.cached(request)
        if old is not None:
            return Receipt(provider_content(old), "live:" + request["request_key"])
        remaining = (self.policy.deadline - datetime.now(UTC)).total_seconds()
        if remaining <= 1:
            raise LightBlocked("deadline", "pending")
        key = self.key_file.read_text().strip()
        if not key:
            raise ValueError("empty_api_key")
        body = {
            "model": request["model"],
            **request["generation"],
            "stream": False,
            "response_format": request.get("response_format")
            or response_format(request),
            "messages": [
                {"role": "system", "content": request["system"]},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "schema": request["response_schema"],
                            "event": request["input"],
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        }
        input_bound = len(json.dumps(body, ensure_ascii=False).encode()) + 1024
        cost = (
            Decimal(input_bound) * self.policy.input_rub_per_million
            + Decimal(request["generation"]["max_tokens"])
            * self.policy.output_rub_per_million
        ) / 1000000
        timeout = min(90, remaining - 1)
        old = self.journal.reserve(request, self.policy, cost, timeout)
        if old is not None:
            return Receipt(provider_content(old), "live:" + request["request_key"])
        try:
            with httpx.Client(
                transport=self.transport, follow_redirects=False
            ) as client:
                response = client.post(
                    self.base_url + "/chat/completions",
                    json=body,
                    headers={"Authorization": "Bearer " + key},
                    timeout=httpx.Timeout(timeout, connect=min(10, timeout)),
                )
            if response.status_code != 200:
                self.journal.unknown(request["request_key"])
                raise LightBlocked("http_" + str(response.status_code))
            try:
                data = response.json()
            except ValueError:
                data = {"invalid_provider_json": True}
            usage = data.get("usage", {}) if isinstance(data, dict) else {}
            # Complete transport response is durable before content/schema validation.
            self.journal.complete(request, data, usage)
        except LightBlocked:
            raise
        except BaseException:
            self.journal.unknown(request["request_key"])
            raise
        return Receipt(
            provider_content(data), "live:" + request["request_key"], dispatched=True
        )
