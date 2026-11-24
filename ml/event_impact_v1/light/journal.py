"""Durable exact responses and atomic pre-dispatch reservation. Own schema only."""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

from psycopg.types.json import Jsonb

from ..contracts import fingerprint
from .engine import request_identity


class LightBlocked(Exception):
    def __init__(self, reason, status="needs_review"):
        super().__init__(reason)
        self.reason, self.status = reason, status


@dataclass(frozen=True)
class LivePolicy:
    authorization_id: str
    deadline: datetime
    max_attempts: int
    rub_limit: Decimal
    input_rub_per_million: Decimal
    output_rub_per_million: Decimal
    pricing_evidence: str
    model: str
    provider_id: str

    def validate(self):
        if (
            not self.authorization_id.strip()
            or not self.model.strip()
            or not self.provider_id.strip()
            or self.deadline.utcoffset() is None
        ):
            raise ValueError("invalid_authorization")
        if not 1 <= self.max_attempts <= 10000 or not self.pricing_evidence.strip():
            raise ValueError("explicit_limits_and_pricing_required")
        if not all(
            v.is_finite() and v > 0
            for v in (
                self.rub_limit,
                self.input_rub_per_million,
                self.output_rub_per_million,
            )
        ):
            raise ValueError("positive_finite_rub_prices_required")

    def payload(self):
        self.validate()
        return {
            key: str(value) if isinstance(value, (datetime, Decimal)) else value
            for key, value in asdict(self).items()
        }


class Journal:
    def __init__(self, connection):
        self.db = connection

    def migrate(self):
        with self.db.transaction():
            self.db.execute(
                Path(__file__)
                .parents[1]
                .joinpath("migrations/002_light.sql")
                .read_text()
            )

    def _validate_request(self, request):
        if request_identity(request) != request["request_key"]:
            raise ValueError("request_integrity_error")

    def cached(self, request):
        self._validate_request(request)
        row = self.db.execute(
            "SELECT * FROM event_impact.light_requests WHERE request_key=%s",
            (request["request_key"],),
        ).fetchone()
        if row is None:
            return None
        if row["execution_mode"] != request["execution_mode"]:
            raise ValueError("execution_mode_mismatch")
        if row["status"] == "complete":
            if row["response_hash"] != fingerprint(row["response"]):
                raise ValueError("response_integrity_error")
            return row["response"]
        if (
            row["status"] == "reserved"
            and row["reserved_until"]
            and row["reserved_until"] > datetime.now(UTC)
        ):
            raise LightBlocked("request_inflight", "pending")
        if row["status"] == "reserved":
            self.unknown(request["request_key"])
        raise LightBlocked("unknown_spent")

    def replay(self, request, response):
        self._validate_request(request)
        if request["execution_mode"] != "fixture_replay":
            raise ValueError("replay_cannot_populate_live_cache")
        old = self.cached(request)
        if old is not None:
            if fingerprint(old) != fingerprint(response):
                raise ValueError("replay_response_changed")
            return old
        self.db.execute(
            """INSERT INTO event_impact.light_requests
          (request_key,execution_mode,request,response,response_hash,status,usage,finished_at)
          VALUES(%s,'fixture_replay',%s,%s,%s,'complete','{}',now()) ON CONFLICT DO NOTHING""",
            (
                request["request_key"],
                Jsonb(request),
                Jsonb(response),
                fingerprint(response),
            ),
        )
        stored = self.cached(request)
        if fingerprint(stored) != fingerprint(response):
            raise ValueError("replay_response_changed")
        return stored

    def reserve(self, request, policy, cost, timeout_seconds):
        policy.validate()
        self._validate_request(request)
        if (
            request["model"] != policy.model
            or request["provider_id"] != policy.provider_id
        ):
            raise ValueError("authorization_model_or_provider_mismatch")
        if request["execution_mode"] != "live":
            raise ValueError("non_live_reservation")
        if not cost.is_finite() or cost <= 0:
            raise ValueError("invalid_reservation_cost")
        cost = cost.quantize(Decimal("0.000001"), rounding=ROUND_CEILING)
        # Commit stale-attempt classification before the reservation transaction.
        self.db.execute(
            "UPDATE event_impact.light_requests SET status='unknown_spent',finished_at=now() WHERE status='reserved' AND reserved_until<=now()"
        )
        with self.db.transaction():
            self.db.execute("SELECT pg_advisory_xact_lock(747103,2)")
            old = self.cached(request)
            if old is not None:
                return old
            if datetime.now(UTC) >= policy.deadline:
                raise LightBlocked("deadline", "pending")
            data = policy.payload()
            digest = fingerprint(data)
            row = self.db.execute(
                "SELECT policy_hash FROM event_impact.light_authorizations WHERE authorization_id=%s",
                (policy.authorization_id,),
            ).fetchone()
            if row and row["policy_hash"] != digest:
                raise LightBlocked("authorization_policy_changed")
            self.db.execute(
                "INSERT INTO event_impact.light_authorizations(authorization_id,policy_hash,policy) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",
                (policy.authorization_id, digest, Jsonb(data)),
            )
            used = self.db.execute(
                """SELECT count(*) AS n,coalesce(sum(reserved_rub),0) AS rub
             FROM event_impact.light_requests WHERE authorization_id=%s""",
                (policy.authorization_id,),
            ).fetchone()
            if used["n"] >= policy.max_attempts:
                raise LightBlocked("attempt_limit", "pending")
            if used["rub"] + cost > policy.rub_limit:
                raise LightBlocked("rub_limit", "pending")
            self.db.execute(
                """INSERT INTO event_impact.light_requests
             (request_key,execution_mode,authorization_id,request,status,reserved_rub,reserved_until)
             VALUES(%s,'live',%s,%s,'reserved',%s,%s)""",
                (
                    request["request_key"],
                    policy.authorization_id,
                    Jsonb(request),
                    cost,
                    datetime.now(UTC) + timedelta(seconds=timeout_seconds + 30),
                ),
            )
        return None

    def complete(self, request, response, usage):
        row = self.db.execute(
            """UPDATE event_impact.light_requests SET response=%s,response_hash=%s,
         usage=%s,status='complete',finished_at=now() WHERE request_key=%s AND status IN ('reserved','unknown_spent') RETURNING request_key""",
            (
                Jsonb(response),
                fingerprint(response),
                Jsonb(usage),
                request["request_key"],
            ),
        ).fetchone()
        if not row:
            raise LightBlocked("reservation_lost")

    def unknown(self, key):
        self.db.execute(
            "UPDATE event_impact.light_requests SET status='unknown_spent',finished_at=now() WHERE request_key=%s AND status='reserved'",
            (key,),
        )

    def save_results(self, light, combined):
        with self.db.transaction():
            self.db.execute(
                """INSERT INTO event_impact.light_results
             (artifact_id,event_id,event_version,input_fingerprint,request_key,status,result)
             VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (
                    light.artifact_id,
                    light.event_id,
                    light.event_version,
                    light.input_fingerprint,
                    light.request_key,
                    light.status,
                    Jsonb(light.model_dump()),
                ),
            )
            self.db.execute(
                """INSERT INTO event_impact.combined_results
             (artifact_id,event_id,event_version,rules_artifact_id,light_artifact_id,result)
             VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (
                    combined.artifact_id,
                    combined.event_id,
                    combined.event_version,
                    combined.rules_artifact_id,
                    combined.light_artifact_id,
                    Jsonb(combined.model_dump()),
                ),
            )
