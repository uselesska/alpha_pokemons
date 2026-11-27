"""Read the gateway's balance metadata and support an explicit paid refresh."""

import hashlib
import json
import math
import os
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import time
from urllib.parse import urlsplit, urlunsplit

import httpx

from ml.event_corpus_v1.locking import writer_lock

PROBE_MODEL = "google/gemma-4-26b-a4b-it"
PROBE_COOLDOWN_SECONDS = 60


class BudgetRefreshBusy(Exception):
    pass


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
        result.update(balance_snapshot(spent, limit, reset))
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        pass  # Never return upstream error bodies, URLs, headers or key metadata.
    return result if result["checked_at"] else cached_balance(base, key) or result


def balance_snapshot(spent, limit, reset=None):
    return {
        "state": "unlimited"
        if limit is None
        else "ready"
        if spent < limit
        else "exhausted",
        "currency": "RUB",
        "spent_rub": float(spent),
        "limit_rub": float(limit) if limit is not None else None,
        "remaining_rub": float(max(limit - spent, Decimal(0)))
        if limit is not None
        else None,
        "reset_at": reset,
        "checked_at": datetime.now(UTC).isoformat(),
    }


def snapshot_path(base, key):
    state_dir = os.environ.get("ML_STATE_DIR")
    directory = (
        Path(state_dir)
        if state_dir
        else Path(__file__).resolve().parents[1] / ".scratch"
    )
    fingerprint = hashlib.sha256(f"{base.rstrip('/')}\0{key}".encode()).hexdigest()
    return directory / "budget" / f"{fingerprint}.json"


def cached_balance(base, key):
    try:
        return json.loads(snapshot_path(base, key).read_text())
    except (OSError, ValueError):
        return None


def refresh_gateway_budget(*, transport=None):
    base = os.environ.get("LLM_BASE_URL", "").strip()
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not base or not key:
        raise ValueError("gateway_not_configured")
    metadata_url(base, "")
    # The probe uses the same OpenAI-compatible base as ordinary model requests.
    url = base.rstrip("/") + "/chat/completions"
    if urlsplit(url).scheme != "https":
        raise ValueError("invalid_gateway_url")

    snapshot = snapshot_path(base, key)
    attempt = snapshot.with_suffix(".attempt")
    try:
        with writer_lock(snapshot.with_suffix(".lock")):
            if (
                attempt.exists()
                and time() - attempt.stat().st_mtime < PROBE_COOLDOWN_SECONDS
            ):
                raise BudgetRefreshBusy
            # Reserve before sending. A timeout or crash may still have incurred a charge.
            attempt.touch()
            with (
                httpx.Client(
                    timeout=httpx.Timeout(20, connect=3),
                    follow_redirects=False,
                    transport=transport
                    if transport is not None
                    else httpx.HTTPTransport(retries=0),
                ) as client,
                client.stream(
                    "POST",
                    url,
                    headers={"Authorization": "Bearer " + key},
                    json={
                        "model": PROBE_MODEL,
                        "messages": [{"role": "user", "content": "Ответь: ОК."}],
                        "max_tokens": 8,
                        "temperature": 0,
                    },
                ) as response,
            ):
                response.raise_for_status()
                spent = amount(response.headers["x-litellm-key-spend"])
                limit = amount(response.headers["x-litellm-key-max-budget"])
            result = balance_snapshot(spent, limit)
            temporary = snapshot.with_suffix(".tmp")
            temporary.write_text(json.dumps(result))
            temporary.replace(snapshot)
            return result
    except ValueError as error:
        if str(error) == "another_writer_is_active":
            raise BudgetRefreshBusy from None
        raise
