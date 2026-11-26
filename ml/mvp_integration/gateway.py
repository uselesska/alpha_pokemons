"""OpenAI-compatible gateway client for the live ML runtime, configured from env.

Replaces the pilot-only ControlledRunner (hardcoded gateway URL, gateway-specific
metadata endpoints, fixed run id). Every dispatch is reserved in the same SQLite
ledger before the HTTP call and finished after it, so trace usage
(trace_bridge.usage_for) and the request budget (live_policy) keep working.
Uncertain outcomes are never retried automatically.
"""

import json
import os
import sqlite3
import time
from datetime import UTC, datetime

import httpx

from ml.business_analysis_v1.research_ledger import Ledger
from ml.event_corpus_v1.locking import writer_lock
from ml.semantic_feed_v1 import rule_recheck


def run_id():
    return os.environ.get("ML_RUN_ID") or "radar-live"


def live_deadline_open():
    """Optional absolute, timezone-aware cutoff, checked on every dispatch."""
    raw = os.environ.get("ML_LIVE_STOP_AT", "").strip()
    if not raw:
        return True
    try:
        deadline = datetime.fromisoformat(raw)
        if deadline.utcoffset() is None:
            raise ValueError("timezone_required")
    except ValueError:
        raise ValueError("invalid_ML_LIVE_STOP_AT") from None
    return datetime.now(UTC) < deadline


def max_requests():
    """Cumulative cap of paid requests for ML_RUN_ID; cache hits and gateway errors are free."""
    if not live_deadline_open():
        return 0
    try:
        value = int(os.environ.get("ML_MAX_LIVE_REQUESTS") or 300)
    except ValueError:
        raise ValueError("invalid_ML_MAX_LIVE_REQUESTS") from None
    return max(value, 0)


def configured():
    return bool(os.environ.get("LLM_BASE_URL") and os.environ.get("LLM_API_KEY"))


def used_requests(ledger):
    if not ledger.exists():
        return 0
    with sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True) as db:
        try:
            if os.environ.get("ML_DISCOVERY_LLM_MODE") == "low_20k":
                return db.execute(
                    "SELECT count(*) FROM attempts WHERE run_id=?", (run_id(),)
                ).fetchone()[0]
            # A gateway error status or an unreachable gateway produced no generation.
            return db.execute(
                "SELECT count(*) FROM attempts WHERE run_id=? AND status<>'http_error'",
                (run_id(),),
            ).fetchone()[0]
        except sqlite3.OperationalError:
            return 0


class GatewayRunner:
    def __init__(self, *, client, ledger):
        if not configured():
            raise ValueError("gateway_not_configured")
        self.client = client
        self.base = os.environ["LLM_BASE_URL"].rstrip("/")
        self.headers = {"Authorization": "Bearer " + os.environ["LLM_API_KEY"]}
        # The cache key stays on the original body; only the dispatched model may
        # be renamed to the gateway's id for the same approved model.
        self.model = os.environ.get("ML_LLM_MODEL") or None
        self.ledger = Ledger(ledger)
        self.lock = self.ledger.path.parent / "gateway.guard"

    def complete(self, body, case_id):
        explicit_recheck = self._is_rule_recheck(body)
        request = (
            dict(body, model=self.model)
            if self.model and not explicit_recheck
            else body
        )
        with writer_lock(self.lock):
            if used_requests(self.ledger.path) >= max_requests():
                raise ValueError("semantic_attempt_limit")
            with sqlite3.connect(self.ledger.path, timeout=5) as db:
                attempt = db.execute(
                    """INSERT INTO attempts
                    (run_id,bucket,model,prompt_version,case_id,stage,reserved_at,status)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        run_id(),
                        "analyst",
                        request["model"],
                        rule_recheck.VERSION
                        if explicit_recheck
                        else "fulltext-runtime/1",
                        case_id,
                        "SemanticRuleRecheck" if explicit_recheck else "Analyst",
                        datetime.now(UTC).isoformat(),
                        "unknown_spent",
                    ),
                ).lastrowid
        status, usage, raw = "unknown_spent", None, None
        finish_reason, http_status = None, None
        started = time.perf_counter()
        try:
            response = self.client.post(
                self.base + "/chat/completions", headers=self.headers, json=request
            )
            http_status = response.status_code
            response.raise_for_status()
            payload = response.json()
            usage = payload.get("usage")
            choice = payload["choices"][0]
            finish_reason = choice.get("finish_reason")
            raw = choice["message"]["content"]
            status = (
                "ok"
                if isinstance(raw, str)
                and raw.strip()
                and finish_reason in ("stop", None)
                else "invalid_response"
            )
        except httpx.TimeoutException:
            status = "timeout"
        except httpx.HTTPError:
            status = "http_error"
        except (ValueError, KeyError, TypeError, IndexError):
            status = "invalid_response"
        finally:
            self.ledger.finish(
                attempt,
                status=status,
                usage=usage,
                reason=f"latency={time.perf_counter() - started:.1f}s",
                trace=(
                    json.dumps(
                        {
                            "finish_reason": finish_reason
                            if finish_reason
                            in (None, "stop", "length", "content_filter", "tool_calls")
                            else "other",
                            "http_status": http_status,
                            "reasoning_effort": body.get("reasoning_effort"),
                            "max_tokens": body.get("max_tokens"),
                        }
                    )
                    if os.environ.get("ML_DISCOVERY_LLM_MODE") == "low_20k"
                    else None
                ),
            )
        if status != "ok":
            raise ValueError("gateway_" + status)
        return raw

    @staticmethod
    def _is_rule_recheck(body):
        if (
            os.environ.get("ML_SEMANTIC_RULE_RECHECK") != "1"
            or os.environ.get("ML_DISCOVERY_LLM_MODE") != "low_20k"
            or body.get("model") != rule_recheck.MODEL
        ):
            return False
        try:
            response_name = body["response_format"]["json_schema"]["name"]
            payload = json.loads(body["messages"][1]["content"])
            note = payload["rule_recheck"]
            return (
                response_name == "semantic_decision"
                and note["version"] == rule_recheck.VERSION
                and note["reason"] == "initial_semantic_rejection"
                and note["initial_decision"] in rule_recheck.REJECTED
            )
        except (KeyError, IndexError, TypeError, ValueError):
            return False
