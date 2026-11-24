"""Durable, bounded dispatch for live event matching. Offline is the CLI default."""

import json
import sqlite3
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .matching import fingerprint
from .review import ReviewError


class ReviewLedger:
    def __init__(self, path, gateway, *, max_attempts, budget, prices):
        if type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("a positive attempt limit is required")
        self.budget = None if budget is None else positive_decimal(budget)
        self.prices = {}
        self.currency = ""
        if self.budget is not None:
            currency = (prices or {}).get("currency", "")
            if currency not in {"USD", "RUB", "EUR"}:
                raise ValueError("verified price currency is required")
            for model, rates in prices.get("models", {}).items():
                self.prices[model] = (
                    positive_decimal(rates["input_per_million"]),
                    positive_decimal(rates["output_per_million"]),
                )
            if not self.prices:
                raise ValueError("verified model prices are required")
            self.currency = currency
        elif prices is not None:
            raise ValueError("prices require a monetary budget")
        self.max_attempts = max_attempts
        self.gateway = gateway
        file = Path(path)
        # Exclusive creation also gives a private mode on the Linux deployment host.
        try:
            file.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
        self.connection = sqlite3.connect(file, timeout=5)
        self.connection.execute("""
            CREATE TABLE IF NOT EXISTS attempts (
                request_key TEXT PRIMARY KEY, model TEXT NOT NULL, currency TEXT NOT NULL,
                reserved TEXT NOT NULL, response TEXT, status TEXT NOT NULL
            )
        """)

    def close(self):
        self.connection.close()

    def __call__(self, request):
        key = fingerprint(request)
        model = request["model"]
        reserve = Decimal(0)
        if self.budget is not None:
            rate = self.prices.get(model)
            if rate is None:
                raise ReviewError("unverified_pricing")
            input_bound = (
                len(json.dumps(request["messages"], ensure_ascii=False).encode()) + 1024
            )
            reserve = (
                input_bound * rate[0] + request["max_tokens"] * rate[1]
            ) / 1_000_000
        with self.connection:
            self.connection.execute("BEGIN IMMEDIATE")
            rows = self.connection.execute(
                "SELECT currency, reserved, response, status FROM attempts"
            ).fetchall()
            previous = self.connection.execute(
                "SELECT response, status FROM attempts WHERE request_key = ?", (key,)
            ).fetchone()
            if previous:
                if previous[1] == "complete":
                    return json.loads(previous[0])
                raise ReviewError("unknown_spent_cached")
            if any(row[0] != self.currency for row in rows):
                raise ReviewError("budget_currency_mismatch")
            if len(rows) >= self.max_attempts:
                raise ReviewError("attempt_limit")
            if (
                self.budget is not None
                and sum((Decimal(row[1]) for row in rows), Decimal(0)) + reserve
                > self.budget
            ):
                raise ReviewError("budget_limit")
            # A crash or transport failure leaves a durable unknown charge. It cannot be replayed.
            self.connection.execute(
                "INSERT INTO attempts VALUES (?, ?, ?, ?, NULL, 'unknown_spent')",
                (key, model, self.currency, str(reserve)),
            )
        response = self.gateway(request)
        with self.connection:
            self.connection.execute(
                "UPDATE attempts SET response = ?, status = 'complete' WHERE request_key = ?",
                (json.dumps(response, ensure_ascii=False), key),
            )
        return response

    def summary(self):
        rows = self.connection.execute(
            "SELECT model, reserved, response, status FROM attempts"
        ).fetchall()
        costs = [optional_cost(row[2]) for row in rows if row[3] == "complete"]
        known = [cost for cost in costs if cost is not None]
        transport_unknown = sum(row[3] != "complete" for row in rows)
        unreported_cost = len(costs) - len(known)
        return {
            "currency": self.currency or None,
            "attempts": len(rows),
            "unknown_spent": transport_unknown + unreported_cost,
            "transport_unknown": transport_unknown,
            "unreported_cost": unreported_cost,
            "reserved_upper_bound": str(
                sum((Decimal(row[1]) for row in rows), Decimal(0))
            )
            if self.budget is not None
            else None,
            "reported_cost_without_currency": str(sum(known, Decimal(0)))
            if known
            else None,
        }


def optional_cost(response):
    try:
        amount = Decimal(str(json.loads(response)["usage"]["cost"]))
        return amount if amount.is_finite() and amount >= 0 else None
    except (InvalidOperation, TypeError, KeyError, ValueError):
        return None


def positive_decimal(value):
    try:
        amount = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("expected a positive, finite budget or unit price") from error
    if not amount.is_finite() or amount <= 0:
        raise ValueError("expected a positive, finite budget or unit price")
    return amount
