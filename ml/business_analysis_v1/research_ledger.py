"""One durable counter across runs; reservations survive crashes as spent attempts."""

import json
import sqlite3
from datetime import UTC, datetime

LIMITS = {"smoke": 8, "analyst": 32, "critic": 32, "reserve": 28}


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

    def authorize_two_unknown_cost_attempts(self):
        """One explicit user exception, never replenished by a new run_id."""
        with sqlite3.connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            used = db.execute("SELECT count(*) FROM attempts").fetchone()[0]
            db.execute(
                "INSERT OR IGNORE INTO monetary_exception VALUES (1, ?, ?)",
                (
                    used + 2,
                    "User approved proceeding despite unknown pricing, 2026-10-23; bounded two-request smoke",
                ),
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
        monetary_control_verified=False,
    ):
        # Caller must establish provider/team monetary control, not infer it from token counts.
        if bucket not in LIMITS or stage not in ("Analyst", "Critic"):
            raise ValueError("invalid allocation or stage")
        with sqlite3.connect(self.path, timeout=5) as db:
            db.execute("BEGIN IMMEDIATE")
            total = db.execute("SELECT count(*) FROM attempts").fetchone()[0]
            exception = db.execute(
                "SELECT total_limit FROM monetary_exception WHERE id=1"
            ).fetchone()
            if not monetary_control_verified and (
                exception is None or total >= exception[0]
            ):
                raise ValueError("monetary_control_unverified")
            used = db.execute(
                "SELECT count(*) FROM attempts WHERE bucket=?", (bucket,)
            ).fetchone()[0]
            if total >= 100 or used >= LIMITS[bucket]:
                raise ValueError("request_budget_exhausted")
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
            "remaining": 100 - used,
            "buckets": {
                k: {"used": buckets.get(k, 0), "remaining": v - buckets.get(k, 0)}
                for k, v in LIMITS.items()
            },
        }
