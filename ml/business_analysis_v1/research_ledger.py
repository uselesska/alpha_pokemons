"""One durable counter across runs; reservations survive crashes as spent attempts."""

import json
import sqlite3
from datetime import UTC, datetime

BUCKETS = ("smoke", "analyst", "critic", "reserve")


class Ledger:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, bucket TEXT NOT NULL,
                model TEXT NOT NULL, prompt_version TEXT NOT NULL, case_id TEXT NOT NULL,
                stage TEXT NOT NULL, reserved_at TEXT NOT NULL,
                status TEXT NOT NULL, usage TEXT, cost_rub REAL, reason TEXT, trace TEXT)""")
            db.execute(
                "CREATE TABLE IF NOT EXISTS monetary_exception (id INTEGER PRIMARY KEY CHECK(id=1), total_limit INTEGER NOT NULL, authorization TEXT NOT NULL)"
            )

    def reserve(
        self,
        *,
        run_id,
        bucket,
        model,
        prompt_version,
        case_id,
        stage,
        gateway_remaining=None,
    ):
        if bucket not in BUCKETS or stage not in ("Analyst", "Critic"):
            raise ValueError("invalid allocation or stage")
        if type(gateway_remaining) not in (
            int,
            float,
        ) or not 70 < gateway_remaining < float("inf"):
            raise ValueError("gateway_balance_unavailable_or_exhausted")
        with sqlite3.connect(self.path, timeout=5) as db:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """INSERT INTO attempts
                (run_id,bucket,model,prompt_version,case_id,stage,reserved_at,status)
                VALUES (?,?,?,?,?,?,?,?)""",
                (
                    run_id,
                    bucket,
                    model,
                    prompt_version,
                    case_id,
                    stage,
                    datetime.now(UTC).isoformat(),
                    "unknown_spent",
                ),
            )
            return cursor.lastrowid

    def finish(
        self, attempt_id, *, status, usage=None, cost_rub=None, reason=None, trace=None
    ):
        if status not in (
            "ok",
            "refused",
            "invalid_response",
            "http_error",
            "timeout",
            "unknown_spent",
        ):
            raise ValueError("invalid status")
        if cost_rub is not None and (
            type(cost_rub) not in (int, float) or not 0 <= cost_rub < float("inf")
        ):
            raise ValueError("invalid cost")
        with sqlite3.connect(self.path) as db:
            cursor = db.execute(
                """UPDATE attempts SET status=?,usage=?,cost_rub=?,reason=?,trace=?
                WHERE id=? AND status='unknown_spent' """,
                (
                    status,
                    json.dumps(usage) if usage is not None else None,
                    cost_rub,
                    reason,
                    trace,
                    attempt_id,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("unknown or already finalized attempt")

    def balance(self):
        with sqlite3.connect(self.path) as db:
            buckets = dict(
                db.execute("SELECT bucket,count(*) FROM attempts GROUP BY bucket")
            )
        used = sum(buckets.values())
        return {
            "used": used,
            "buckets": buckets,
            "policy": "gateway_remaining > 70; no count ceiling",
        }
