"""Sequential opt-in semantic dispatch with one cross-run lock and spent reservations."""

import json
import math
import sqlite3
import time
from pathlib import Path

import httpx

from ml.business_analysis_v1.live_smoke import BASE, Live
from ml.business_analysis_v1.research_ledger import Ledger
from ml.event_corpus_v1.locking import writer_lock

from .semantic import MODEL, PROMPT_VERSION, fingerprint, write_new


def request_cost_bound(body, pricing, *, budget_unit):
    """Require Gateway-derived prices and explicit matching monetary units."""
    if (
        not isinstance(pricing, dict)
        or pricing.get("source") != "gateway_model_metadata"
        or not isinstance(budget_unit, str)
        or not budget_unit
        or pricing.get("unit") != budget_unit
        or pricing.get("model") != body["model"]
        or pricing.get("output_limit_includes_reasoning") is not True
    ):
        raise ValueError("verified_gateway_pricing_unavailable")
    if type(body.get("max_tokens")) is not int or body["max_tokens"] < 1:
        raise ValueError("invalid_generation_limit")
    costs = [
        pricing.get(key) for key in ("input_cost_per_token", "output_cost_per_token")
    ]
    if any(type(c) not in (int, float) or not math.isfinite(c) or c < 0 for c in costs):
        raise ValueError("verified_gateway_pricing_unavailable")
    # UTF-8 bytes conservatively bound byte-token input; include message/schema overhead.
    input_bound = len(json.dumps(body, ensure_ascii=False).encode()) + 4096
    bound = input_bound * costs[0] + body["max_tokens"] * costs[1]
    if not math.isfinite(bound):
        raise ValueError("invalid_gateway_cost_bound")
    return bound


class ControlledRunner:
    def __init__(
        self,
        *,
        client,
        key,
        ledger,
        output,
        live=False,
        max_attempts=5,
        pricing=None,
        budget_unit=None,
        supported_reasoning=(),
        sequential_pilot=False,
    ):
        if not live:
            raise ValueError("live_disabled")
        if type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("invalid_attempt_limit")
        if type(sequential_pilot) is not bool:
            raise ValueError("invalid_sequential_pilot_authorization")
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=True)
        self.ledger = ledger if isinstance(ledger, Ledger) else Ledger(Path(ledger))
        self.gateway = Live(client, key, self.ledger, self.output)
        self.limit = max_attempts
        self.pricing, self.budget_unit = pricing, budget_unit
        self.supported_reasoning = tuple(supported_reasoning)
        self.sequential_pilot = sequential_pilot
        self.lock = self.ledger.path.parent / "visual-pipeline.guard"
        with sqlite3.connect(self.ledger.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS semantic_reservations (
                attempt_id INTEGER PRIMARY KEY, budget_reset TEXT NOT NULL,
                upper_cost REAL NOT NULL)""")

    @property
    def stopped(self):
        return self.gateway.stopped

    def telemetry(self):
        """Aggregate this run's immutable artifacts without contacting the Gateway."""
        reservations = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in self.output.glob("attempt-*-reservation.json")
        ]
        results = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in self.output.glob("attempt-*-result.json")
        ]
        by_attempt = {r["attempt_id"]: r for r in results}
        tokens, latency, unknown = 0, 0, 0
        reported_cost, reasoning_tokens = 0, 0
        for reservation in reservations:
            result = by_attempt.get(reservation["attempt_id"])
            if not result:
                unknown += 1
                continue
            unknown += int(
                result["status"] in ("unknown_spent", "timeout", "http_error")
            )
            usage = result.get("usage")
            total = usage.get("total_tokens") if isinstance(usage, dict) else None
            if type(total) is int and total >= 0:
                tokens += total
            if isinstance(usage, dict):
                cost = usage.get("cost")
                if type(cost) in (int, float) and math.isfinite(cost) and cost >= 0:
                    reported_cost += cost
                details = usage.get("completion_tokens_details")
                reasoning = (
                    details.get("reasoning_tokens")
                    if isinstance(details, dict)
                    else None
                )
                if type(reasoning) is int and reasoning >= 0:
                    reasoning_tokens += reasoning
            elapsed = result.get("latency_seconds")
            if (
                type(elapsed) in (int, float)
                and math.isfinite(elapsed)
                and elapsed >= 0
            ):
                latency += elapsed
        return {
            "attempts": len(reservations),
            "total_tokens": tokens,
            "reasoning_tokens": reasoning_tokens,
            "reported_usage_cost": reported_cost,
            "cost_currency": None,
            "latency_seconds": latency,
            "cost_upper_bound": (
                None
                if any(r["cost_upper_bound"] is None for r in reservations)
                else sum(r["cost_upper_bound"] for r in reservations)
            ),
            "unknown_cost_attempts": sum(
                r["cost_upper_bound"] is None for r in reservations
            ),
            "cost_unit": self.budget_unit,
            "unknown_spent": unknown,
            "gateway_budgets": self.gateway.budgets,
            "actual_cost": None,
            "actual_cost_status": "not_independently_reconciled",
        }

    def preflight(
        self,
        *,
        model=MODEL,
        reasoning_effort=None,
        max_tokens=3000,
        contract_probe=False,
    ):
        """Read metadata only; never infer prices, units or reasoning support."""
        if model != MODEL:
            raise ValueError("unsupported_semantic_model")
        if not hasattr(self, "capabilities"):
            whitelist = (
                "max_input_tokens",
                "max_output_tokens",
                "max_tokens",
                "input_cost_per_token",
                "output_cost_per_token",
                "currency",
                "pricing_currency",
                "output_limit_includes_reasoning",
                "supported_reasoning_efforts",
            )
            safe = {"model": model, "models": [], "model_info": {}, "budget": {}}
            try:
                responses = {}
                for name, endpoint in (
                    ("models", "/v1/models"),
                    ("model_info", "/model/info"),
                    ("budget", "/key/info"),
                ):
                    response = self.gateway.client.get(
                        BASE + endpoint, headers=self.gateway.headers
                    )
                    safe[name + "_status"] = response.status_code
                    response.raise_for_status()
                    responses[name] = response.json()
                safe["models"] = [
                    {k: item[k] for k in ("id", *whitelist) if k in item}
                    for item in responses["models"].get("data", [])
                    if item.get("id") == model
                ]
                entries = responses["model_info"].get(
                    "data", responses["model_info"].get("models", [])
                )
                matches = [
                    item.get("model_info", {})
                    for item in entries
                    if item.get("model_name") == model
                ]
                if len(matches) == 1:
                    safe["model_info"] = {
                        k: matches[0][k] for k in whitelist if k in matches[0]
                    }
                info = responses["budget"]["info"]
                safe["budget"] = {
                    k: info[k]
                    for k in ("currency", "budget_currency", "budget_reset_at")
                    if k in info
                }
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                safe["error"] = "gateway_capability_metadata_unavailable"
            self.capabilities = safe
            path = self.output / f"capabilities-{fingerprint(safe)}.json"
            if not path.exists():
                write_new(path, safe)
        safe = self.capabilities
        metadata = safe["model_info"]
        self.budget_unit = safe["budget"].get(
            "currency", safe["budget"].get("budget_currency")
        )
        self.pricing = {
            "source": "gateway_model_metadata",
            "model": model,
            "unit": metadata.get("currency", metadata.get("pricing_currency")),
            **{
                k: metadata.get(k)
                for k in (
                    "input_cost_per_token",
                    "output_cost_per_token",
                    "output_limit_includes_reasoning",
                )
            },
        }
        if not self.sequential_pilot:
            request_cost_bound(
                {"model": model, "max_tokens": max_tokens},
                self.pricing,
                budget_unit=self.budget_unit,
            )
        if not safe["models"]:
            raise ValueError("gateway_model_not_available")
        reasoning = metadata.get("supported_reasoning_efforts", [])
        if not isinstance(reasoning, list) or not all(
            isinstance(v, str) for v in reasoning
        ):
            raise ValueError("reasoning_setting_unverified")
        self.supported_reasoning = tuple(reasoning)
        if (
            reasoning_effort is not None
            and reasoning_effort not in self.supported_reasoning
            and not (self.sequential_pilot and contract_probe)
        ):
            raise ValueError("reasoning_setting_unverified")
        return safe

    def complete(self, body, pair_id, *, contract_probe=False):
        if self.stopped:
            raise ValueError("semantic_runner_stopped")
        if body.get("model") != MODEL:
            raise ValueError("unsupported_semantic_model")
        bound = (
            None
            if self.sequential_pilot
            else request_cost_bound(body, self.pricing, budget_unit=self.budget_unit)
        )
        if "max_tokens" in body and (
            type(body["max_tokens"]) is not int or body["max_tokens"] < 1
        ):
            raise ValueError("invalid_generation_limit")
        if (
            "reasoning_effort" in body
            and body["reasoning_effort"] not in self.supported_reasoning
            and not (self.sequential_pilot and contract_probe)
        ):
            raise ValueError("reasoning_setting_unverified")
        with writer_lock(self.lock):
            remaining = self.gateway.balance()
            with sqlite3.connect(self.ledger.path) as db:
                unbounded = db.execute("""SELECT count(*) FROM attempts a
                        LEFT JOIN semantic_reservations s ON a.id=s.attempt_id
                        WHERE a.status IN ('unknown_spent','timeout','http_error')
                        AND s.attempt_id IS NULL""").fetchone()[0]
                reserved = db.execute(
                    "SELECT coalesce(sum(upper_cost),0) FROM semantic_reservations WHERE budget_reset=?",
                    (str(self.gateway.reset_at),),
                ).fetchone()[0]
                attempts = db.execute(
                    "SELECT count(*) FROM attempts WHERE run_id=?", (self.output.name,)
                ).fetchone()[0]
                prior_attempt = db.execute(
                    "SELECT 1 FROM attempts WHERE run_id=? AND case_id=? LIMIT 1",
                    (self.output.name, pair_id),
                ).fetchone()
            if self.sequential_pilot and prior_attempt:
                raise ValueError("semantic_pair_already_attempted")
            if unbounded and not self.sequential_pilot:
                raise ValueError("unreconciled_gateway_attempts")
            if self.gateway.reset_at is None:
                self.gateway.stopped = True
                raise ValueError("gateway_budget_reset_unavailable")
            allowed = self.gateway.allowed_models
            if not isinstance(allowed, list) or not (
                body["model"] in allowed or "*" in allowed
            ):
                raise ValueError("gateway_model_not_permitted")
            # Retain every upper bound across runs/reset epoch, including uncertain outcomes.
            if remaining <= 70 or (
                not self.sequential_pilot and remaining - reserved - bound <= 70
            ):
                self.gateway.stopped = True
                raise ValueError("gateway_budget_margin_exhausted")
            if attempts >= self.limit:
                raise ValueError("semantic_attempt_limit")
            attempt = self.ledger.reserve(
                run_id=self.output.name,
                bucket="analyst",
                model=body["model"],
                prompt_version=PROMPT_VERSION,
                case_id=pair_id,
                stage="Analyst",
                gateway_remaining=remaining,
            )
            if bound is not None:
                with sqlite3.connect(self.ledger.path) as db:
                    db.execute(
                        "INSERT INTO semantic_reservations VALUES (?,?,?)",
                        (attempt, str(self.gateway.reset_at), bound),
                    )
            record = {
                "attempt_id": attempt,
                "pair_id": pair_id,
                "origin": "live_llm",
                "request": body,
                "status": "unknown_spent",
                "cost_upper_bound": bound,
                "pricing": self.pricing,
                "gateway_remaining_before": remaining,
                "gateway_budget_before": self.gateway.budgets[-1],
                "authorization_mode": (
                    "sequential_pilot"
                    if self.sequential_pilot
                    else "priced_reservation"
                ),
                "contract_probe": contract_probe,
                "actual_cost": None,
            }
            write_new(self.output / f"attempt-{attempt:04}-reservation.json", record)
            status, usage, raw = "unknown_spent", None, None
            started = time.perf_counter()
            try:
                response = self.gateway.client.post(
                    BASE + "/v1/chat/completions",
                    headers=self.gateway.headers,
                    json=body,
                )
                record["http_status"] = response.status_code
                record["raw_api_response_text"] = response.text
                response.raise_for_status()
                payload = response.json()
                record["raw_api_response"] = payload
                usage = payload.get("usage")
                raw = payload["choices"][0]["message"]["content"]
                finish = payload["choices"][0].get("finish_reason")
                record["finish_reason"] = finish
                status = (
                    "ok"
                    if isinstance(raw, str) and finish == "stop"
                    else "invalid_response"
                )
                if payload.get("model") != body["model"]:
                    status = "invalid_response"
            except httpx.TimeoutException:
                status = "timeout"
            except httpx.HTTPError:
                status = "http_error"
            except (ValueError, KeyError, TypeError, IndexError):
                status = "invalid_response"
            finally:
                balance_error = None
                try:
                    after = self.gateway.balance()
                    record["gateway_remaining_after"] = after
                    record["gateway_budget_after"] = self.gateway.budgets[-1]
                    if after <= 70:
                        self.gateway.stopped = True
                except ValueError as exc:
                    balance_error = exc
                    record["gateway_balance_error"] = str(exc)
                record.update(
                    status=status,
                    usage=usage,
                    response=raw,
                    latency_seconds=time.perf_counter() - started,
                )
                path = self.output / f"attempt-{attempt:04}-result.json"
                write_new(path, record)
                self.ledger.finish(attempt, status=status, usage=usage, trace=str(path))
                if balance_error is not None:
                    raise balance_error
            if status != "ok":
                raise ValueError(status)
            return raw
