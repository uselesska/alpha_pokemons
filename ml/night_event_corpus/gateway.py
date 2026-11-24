"""Single-attempt OpenAI-compatible dispatch with durable reservation before I/O."""

import json
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urlsplit

import httpx

from .store import Blocked


class Gateway:
    def __init__(
        self,
        store,
        job,
        *,
        base_url,
        key,
        deadline,
        max_requests=100,
        allow_unpriced=False,
        input_rub_per_million=None,
        output_rub_per_million=None,
        rub_limit=Decimal(600),
        transport=None,
    ):
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("invalid_https_gateway")
        self.store, self.job = store, job
        self.base_url, self.key, self.deadline = base_url.rstrip("/"), key, deadline
        self.max_requests, self.allow_unpriced = max_requests, allow_unpriced
        self.input_price, self.output_price = (
            input_rub_per_million,
            output_rub_per_million,
        )
        self.rub_limit = min(Decimal(600), rub_limit)
        self.client = httpx.Client(transport=transport, follow_redirects=False)

    def close(self):
        self.client.close()

    def __call__(self, spec):
        remaining = (self.deadline - datetime.now(UTC)).total_seconds()
        if remaining <= 2:
            raise Blocked("deadline")
        output_tokens = spec.get("generation", {}).get("max_tokens")
        cost = None
        if (
            self.input_price is not None
            and self.output_price is not None
            and output_tokens is not None
        ):
            # UTF-8 bytes plus overhead deliberately overestimate input token count.
            input_bound = len(json.dumps(spec, ensure_ascii=False).encode()) + 1024
            cost = (
                Decimal(input_bound) * self.input_price
                + Decimal(output_tokens) * self.output_price
            ) / 1000000
        elif not self.allow_unpriced:
            raise Blocked("unverified_pricing")
        key, cached = self.store.reserve(
            self.job, spec, self.max_requests, cost, self.rub_limit, self.deadline
        )
        if cached is not None:
            return parse_response(cached)
        messages = [
            {"role": "system", "content": spec["system"]},
            {
                "role": "user",
                "content": json.dumps(
                    {"schema": spec["schema"], "source": spec["input"]},
                    ensure_ascii=False,
                ),
            },
        ]
        body = {
            "model": spec["model"],
            "messages": messages,
            "temperature": 0,
            "stream": False,
            "response_format": {"type": "json_object"},
        }
        effort = spec.get("generation", {}).get("reasoning_effort")
        if effort is not None:
            body["reasoning_effort"] = effort
        if output_tokens is not None:
            body["max_tokens"] = output_tokens
        try:
            response = self.client.post(
                self.base_url + "/chat/completions",
                headers={"Authorization": "Bearer " + self.key},
                json=body,
                timeout=httpx.Timeout(
                    min(180, remaining - 1), connect=min(10, remaining - 1)
                ),
            )
            if response.status_code != 200:
                # Count even a rejected HTTP attempt; never log provider bodies/credentials.
                self.store.uncertain(key)
                raise Blocked("http_" + str(response.status_code))
            data = response.json()
            self.store.response(key, data, data.get("usage", {}))
        except Blocked:
            raise
        except BaseException:
            self.store.uncertain(key)
            raise
        return parse_response(data)


def parse_response(data):
    choice = data["choices"][0]
    if choice.get("finish_reason") not in {None, "stop"}:
        raise ValueError("model_output_truncated")
    content = choice["message"]["content"]
    if not isinstance(content, str):
        raise TypeError("model_content_not_text")
    text = content.strip()
    if text.startswith("```json\n") and text.endswith("```"):
        text = text[8:-3]
    elif text.startswith("```\n") and text.endswith("```"):
        text = text[4:-3]
    result = json.loads(text)
    if not isinstance(result, dict):
        raise TypeError("model_json_not_object")
    return result
