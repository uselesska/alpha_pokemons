"""PostgreSQL recommendation queue shared with Go migration 0009."""

import secrets
from dataclasses import dataclass
from typing import Any, ClassVar

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


class LeaseLost(Exception):
    pass


@dataclass
class Lease:
    job_id: int
    token: str
    payload: dict[str, Any]


class RecommendationQueue:
    # Полосы: main — обычные расчёты (priority=0), priority — срочные (priority>0), all — все, срочные первыми.
    LANES: ClassVar[dict[str, str]] = {"all": "", "main": "AND priority=0", "priority": "AND priority>0"}

    def __init__(self, dsn: str, pipeline_version: str, lease_seconds: int = 60, lane: str = "all"):
        if not pipeline_version.strip() or not 1 <= lease_seconds <= 600 or lane not in self.LANES:
            raise ValueError("invalid queue settings")
        self.dsn, self.pipeline_version, self.lease_seconds = dsn, pipeline_version, lease_seconds
        self.lane = lane

    def connect(self):
        return psycopg.connect(self.dsn, autocommit=True, connect_timeout=5, row_factory=dict_row)

    def check(self):
        with self.connect() as conn:
            # Check columns used by this worker without changing jobs.
            conn.execute("SELECT lease_token,pipeline_version,priority FROM recommendation_jobs LIMIT 0")
            conn.execute("SELECT payload FROM news_input_versions LIMIT 0")
            conn.execute("SELECT payload FROM company_profile_versions LIMIT 0")
            conn.execute("SELECT payload FROM insight_candidates LIMIT 0")

    def claim(self) -> Lease | None:
        token = secrets.token_hex(24)
        with self.connect() as conn, conn.transaction():
            conn.execute(
                """
                UPDATE recommendation_jobs SET
                    status=CASE WHEN attempts>=max_attempts THEN 'failed' ELSE 'queued' END,
                    finished_at=CASE WHEN attempts>=max_attempts THEN now() ELSE NULL END,
                    lease_token=NULL,lease_expires_at=NULL,last_error='lease_expired'
                WHERE pipeline_version=%s AND status='running' AND lease_expires_at<=now()
            """,
                (self.pipeline_version,),
            )
            row = conn.execute(
                """
                WITH picked AS (
                    SELECT id FROM recommendation_jobs
                    WHERE pipeline_version=%s AND status='queued' AND available_at<=now() AND attempts<max_attempts
                    {lane}
                    ORDER BY priority DESC,available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
                ), claimed AS (
                    UPDATE recommendation_jobs j SET status='running',attempts=attempts+1,started_at=now(),
                        lease_token=%s,lease_expires_at=now()+%s*interval '1 second'
                    FROM picked WHERE j.id=picked.id RETURNING j.*
                )
                SELECT j.id AS job_id,j.company_id,j.role,j.pipeline_version,j.news_input_version_id,
                    j.company_profile_version_id,p.schema_version AS profile_schema_version,
                    n.payload AS news,p.payload AS company_profile
                FROM claimed j JOIN news_input_versions n ON n.id=j.news_input_version_id
                    JOIN company_profile_versions p ON p.id=j.company_profile_version_id
            """.replace("{lane}", self.LANES[self.lane]),
                (self.pipeline_version, token, self.lease_seconds),
            ).fetchone()
            if row is None:
                return None  # Recovery commits even when no work remains.
            return Lease(row["job_id"], token, {"schema_version": "recommendation-input/1", **row})

    def renew(self, lease: Lease):
        with self.connect() as conn:
            result = conn.execute(
                """
                UPDATE recommendation_jobs SET lease_expires_at=now()+%s*interval '1 second'
                WHERE id=%s AND status='running' AND lease_token=%s AND lease_expires_at>now()
            """,
                (self.lease_seconds, lease.job_id, lease.token),
            )
            if result.rowcount != 1:
                raise LeaseLost()

    def finish(self, lease: Lease, result):
        with self.connect() as conn, conn.transaction():
            row = conn.execute(
                """
                SELECT j.company_id,n.source_news_id FROM recommendation_jobs j
                    JOIN news_input_versions n ON n.id=j.news_input_version_id
                WHERE j.id=%s AND j.status='running' AND j.lease_token=%s AND j.lease_expires_at>now()
                FOR UPDATE OF j
            """,
                (lease.job_id, lease.token),
            ).fetchone()
            if row is None:
                raise LeaseLost()
            if result.candidate is not None:
                if (
                    result.candidate.get("company_id") != row["company_id"]
                    or result.candidate.get("news_id") != row["source_news_id"]
                ):
                    raise ValueError("candidate identity mismatch")
                conn.execute(
                    "INSERT INTO insight_candidates(job_id,company_id,payload) VALUES(%s,%s,%s)",
                    (lease.job_id, row["company_id"], Jsonb(result.candidate)),
                )
            conn.execute(
                """
                UPDATE recommendation_jobs SET status='completed',outcome=%s,finished_at=now(),
                    lease_token=NULL,lease_expires_at=NULL,last_error=NULL WHERE id=%s
            """,
                (result.outcome, lease.job_id),
            )

    def fail(self, lease: Lease, code: str, *, retryable=False, delay_seconds=5):
        # All callers use bounded, sanitized diagnostic codes, never provider messages.
        from radar_ai.workers.processing import ProcessingFailure

        checked = ProcessingFailure(code, retryable=retryable)
        if not 0 <= delay_seconds <= 86400:
            raise ValueError("invalid retry delay")
        with self.connect() as conn:
            result = conn.execute(
                """
                UPDATE recommendation_jobs SET
                    status=CASE WHEN %s AND attempts<max_attempts THEN 'queued' ELSE 'failed' END,
                    finished_at=CASE WHEN %s AND attempts<max_attempts THEN NULL ELSE now() END,
                    available_at=now()+%s*interval '1 second',lease_token=NULL,lease_expires_at=NULL,last_error=%s
                WHERE id=%s AND status='running' AND lease_token=%s AND lease_expires_at>now()
            """,
                (checked.retryable, checked.retryable, delay_seconds, checked.code, lease.job_id, lease.token),
            )
            if result.rowcount != 1:
                raise LeaseLost()
