"""Read the gateway's shared key balance without dispatching a model request."""

import json
import math
import os
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit, urlunsplit

import httpx


def amount(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise TypeError("invalid_amount")
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("invalid_amount") from None
    if (
        not result.is_finite()
        or not math.isfinite(float(result))
        or result < Decimal("-0.0000000001")
    ):
        raise ValueError("invalid_amount")
    return max(result, Decimal(0))


def metadata_url(base, override):
    parsed = urlsplit(base)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("invalid_gateway_url")
    path = parsed.path.rstrip("/").removesuffix("/v1") + "/key/info"
    target = urlsplit(override) if override else parsed._replace(path=path)
    # The server's LLM key must never be forwarded to a different origin.
    if (
        (target.scheme, target.hostname, target.port)
        != (parsed.scheme, parsed.hostname, parsed.port)
        or target.username
        or target.password
        or target.query
        or target.fragment
    ):
        raise ValueError("invalid_budget_url")
    return urlunsplit(target)


def gateway_budget(*, transport=None):
    base = os.environ.get("LLM_BASE_URL", "").strip()
    key = os.environ.get("LLM_API_KEY", "").strip()
    result = {
        "state": "not_configured",
        "currency": "RUB",
        "remaining_rub": None,
        "spent_rub": None,
        "limit_rub": None,
        "reset_at": None,
        "checked_at": None,
    }
    if not base or not key:
        return result
    result["state"] = "unavailable"
    try:
        url = metadata_url(base, os.environ.get("LLM_BUDGET_INFO_URL", "").strip())
        with (
            httpx.Client(
                timeout=httpx.Timeout(4, connect=2),
                follow_redirects=False,
                transport=transport,
            ) as client,
            client.stream(
                "GET", url, headers={"Authorization": "Bearer " + key}
            ) as response,
        ):
            response.raise_for_status()
            body = bytearray()
            for chunk in response.iter_bytes():
                body.extend(chunk)
                if len(body) > 65536:
                    raise ValueError("budget_response_too_large")
            data = json.loads(body)
        # Keep only public budget fields; key metadata may also contain secrets.
        info = data["info"]
        if info.get("currency", "RUB") != "RUB":
            raise ValueError("unsupported_budget_currency")
        spent = amount(info["spend"])
        limit = amount(info["max_budget"]) if info["max_budget"] is not None else None
        reset = info.get("budget_reset_at")
        if reset is not None:
            reset = datetime.fromisoformat(reset)
            reset = reset.isoformat() if reset.utcoffset() is not None else None
        result.update(
            state="unlimited"
            if limit is None
            else "ready"
            if spent < limit
            else "exhausted",
            spent_rub=float(spent),
            limit_rub=float(limit) if limit is not None else None,
            remaining_rub=float(max(limit - spent, Decimal(0)))
            if limit is not None
            else None,
            reset_at=reset,
            checked_at=datetime.now(UTC).isoformat(),
        )
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        pass  # Never return upstream error bodies, URLs, headers or key metadata.
    return result
