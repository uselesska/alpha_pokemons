"""PostgreSQL-only durable state, fenced leases, exact cache and prepaid attempts."""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .contracts import digest
from .database import target_database

MOSCOW = ZoneInfo("Europe/Moscow")


class Blocked(Exception):
    pass


class Store:
    def __init__(self, dsn):
        self.db = psycopg.connect(
            dsn,
            autocommit=True,
            row_factory=dict_row,
            connect_timeout=10,
            options="-c statement_timeout=15000 -c lock_timeout=5000",
        )
        row = self.db.execute("SELECT current_database() AS name").fetchone()
        if row["name"] != target_database():
            self.db.close()
            raise ValueError("refusing_unexpected_database")

    def close(self):
        self.db.close()

    def migrate(self):
        with self.db.transaction():
            self.db.execute(
                Path(__file__)
                .with_name("migrations")
                .joinpath("001.up.sql")
                .read_text()
            )

    def enqueue(self, pipeline, age_days=30, limit=500):
        rows = self.db.execute(
            """
        INSERT INTO night_event_corpus.jobs(news_version_id,pipeline,input_hash)
        SELECT n.id,%s,n.input_hash FROM public.news_input_versions n
        WHERE n.created_at >= now() - (%s * interval '1 day')
          AND NOT EXISTS (SELECT 1 FROM night_event_corpus.jobs j WHERE j.news_version_id=n.id AND j.pipeline=%s)
        ORDER BY n.created_at,n.id LIMIT %s ON CONFLICT DO NOTHING RETURNING id
        """,
            (pipeline, age_days, pipeline, limit),
        ).fetchall()
        return len(rows)

    def freeze_batch(self, pipeline, age_days, processed):
        rows = self.db.execute(
            """SELECT n.id FROM public.news_input_versions n
            WHERE (n.created_at >= now() - (%s * interval '1 day')
                   AND NOT n.id=ANY(%s))
            OR EXISTS (SELECT 1 FROM night_event_corpus.jobs j
                       WHERE j.news_version_id=n.id AND j.pipeline=%s
                         AND j.status IN ('pending','running','retryable_failure'))
            ORDER BY n.id""",
            (age_days, processed, pipeline),
        )
        return [row["id"] for row in rows]

    def enqueue_batch(self, pipeline, news_versions):
        self.db.execute(
            """INSERT INTO night_event_corpus.jobs(news_version_id,pipeline,input_hash)
            SELECT n.id,%s,n.input_hash FROM public.news_input_versions n
            WHERE n.id=ANY(%s) ON CONFLICT DO NOTHING""",
            (pipeline, news_versions),
        )

    def selected_publications(self, news_versions):
        return self.db.execute(
            """SELECT id, source_news_id, input_hash FROM public.news_input_versions
               WHERE id = ANY(%s) ORDER BY id""",
            (news_versions,),
        ).fetchall()

    def register_batch(self, batch_id, pipeline, news_versions):
        row = self.db.execute(
            """INSERT INTO night_event_corpus.batch_runs(batch_id,pipeline,news_version_ids)
               VALUES (%s,%s,%s)
               ON CONFLICT (batch_id) DO NOTHING
               RETURNING batch_id""",
            (batch_id, pipeline, news_versions),
        ).fetchone()
        if row is None:
            row = self.db.execute(
                """SELECT pipeline, news_version_ids FROM night_event_corpus.batch_runs
                   WHERE batch_id=%s""",
                (batch_id,),
            ).fetchone()
            if row["pipeline"] != pipeline or row["news_version_ids"] != news_versions:
                raise ValueError("batch_registration_changed")

    def publish_batch_report(self, batch_id, report):
        self.db.execute(
            """UPDATE night_event_corpus.batch_runs SET report=%s, reported_at=now()
               WHERE batch_id=%s AND report IS DISTINCT FROM %s""",
            (Jsonb(report), batch_id, Jsonb(report)),
        )

    def batch_status(self, pipeline, news_versions):
        rows = self.db.execute(
            """SELECT coalesce(j.status,'missing') AS status,count(*) AS n
            FROM unnest(%s::bigint[]) AS input(id)
            LEFT JOIN night_event_corpus.jobs j ON j.news_version_id=input.id AND j.pipeline=%s
            GROUP BY 1""",
            (news_versions, pipeline),
        )
        return {row["status"]: row["n"] for row in rows}

    def claim(self, pipeline, news_versions=None):
        token = str(uuid.uuid4())
        with self.db.transaction():
            # A request that might have left the process is never automatically re-sent.
            self.db.execute("""UPDATE night_event_corpus.requests r SET status='unknown_spent',finished_at=now()
            FROM night_event_corpus.jobs j WHERE r.job_id=j.id AND r.status='reserved'
              AND j.status='running' AND j.lease_until < now()""")
            self.db.execute("""UPDATE night_event_corpus.jobs j SET status='needs_review',lease_token=NULL,
            lease_until=NULL,last_error='unknown_spent',finished_at=now()
            WHERE j.status='running' AND j.lease_until < now()
              AND EXISTS(SELECT 1 FROM night_event_corpus.requests r WHERE r.job_id=j.id AND r.status='unknown_spent')""")
            row = self.db.execute(
                """WITH picked AS (
            SELECT id FROM night_event_corpus.jobs
            WHERE pipeline=%s AND attempts<3
            AND (%s OR news_version_id=ANY(%s)) AND
             ((status IN ('pending','retryable_failure') AND available_at<=now()) OR
              (status='running' AND lease_until<now()))
            ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1)
            UPDATE night_event_corpus.jobs j SET status='running',attempts=attempts+1,
             lease_token=%s,lease_until=now()+interval '5 minutes',finished_at=NULL
            FROM picked WHERE j.id=picked.id RETURNING j.*""",
                (pipeline, news_versions is None, news_versions or [], token),
            ).fetchone()
            # Expired third attempts without in-flight calls must not remain running forever.
            self.db.execute("""UPDATE night_event_corpus.jobs SET status='failed',lease_token=NULL,
             lease_until=NULL,last_error='attempts_exhausted',finished_at=now()
             WHERE attempts>=3 AND status='running' AND lease_until<now()""")
            if row:
                source = self.db.execute(
                    "SELECT payload,input_hash FROM public.news_input_versions WHERE id=%s",
                    (row["news_version_id"],),
                ).fetchone()
                row["payload"] = source["payload"]
                if source["input_hash"] != row["input_hash"]:
                    raise ValueError("immutable_input_hash_changed")
            return row

    def renew(self, job):
        row = self.db.execute(
            """UPDATE night_event_corpus.jobs SET lease_until=now()+interval '5 minutes'
        WHERE id=%s AND lease_token=%s AND status='running' AND lease_until>now() RETURNING id""",
            (job["id"], job["lease_token"]),
        ).fetchone()
        if not row:
            raise Blocked("lease_lost")

    def reserve(self, job, request, max_requests, cost, rub_limit, deadline):
        key = digest(request)
        day = datetime.now(UTC).astimezone(MOSCOW).date()
        with self.db.transaction():
            self.db.execute("SELECT pg_advisory_xact_lock(747102,1)")
            self.renew(job)
            if datetime.now(UTC) >= deadline:
                raise Blocked("deadline")
            old = self.db.execute(
                "SELECT * FROM night_event_corpus.requests WHERE request_key=%s", (key,)
            ).fetchone()
            if old:
                if old["status"] == "complete":
                    return key, old["response"]
                raise Blocked("cached_" + old["status"])
            used = self.db.execute(
                """SELECT count(*) AS n,coalesce(sum(reserved_rub),0) AS rub,
                count(*) FILTER(WHERE reserved_rub IS NULL) AS unknown
                FROM night_event_corpus.requests WHERE day=%s""",
                (day,),
            ).fetchone()
            if max_requests > 0 and used["n"] >= max_requests:
                raise Blocked("request_limit")
            if cost is not None and (used["unknown"] or used["rub"] + cost > rub_limit):
                raise Blocked("rub_limit")
            self.db.execute(
                """INSERT INTO night_event_corpus.requests
             (request_key,job_id,day,stage,model,request,status,reserved_rub)
             VALUES(%s,%s,%s,%s,%s,%s,'reserved',%s)""",
                (
                    key,
                    job["id"],
                    day,
                    request["stage"],
                    request["model"],
                    Jsonb(request),
                    cost,
                ),
            )
        return key, None

    def response(self, key, response, usage):
        # Persist transport response before model parsing or any event transaction.
        self.db.execute(
            """UPDATE night_event_corpus.requests SET response=%s,usage=%s,status='complete',finished_at=now()
        WHERE request_key=%s AND status='reserved'""",
            (Jsonb(response), Jsonb(usage), key),
        )

    def uncertain(self, key):
        self.db.execute(
            """UPDATE night_event_corpus.requests SET status='unknown_spent',finished_at=now()
        WHERE request_key=%s AND status='reserved'""",
            (key,),
        )

    def finish(self, job, result):
        with self.db.transaction():
            self.renew(job)
            for item in result.get("events", []):
                self.db.execute(
                    "INSERT INTO night_event_corpus.events(id) VALUES(%s) ON CONFLICT DO NOTHING",
                    (item["key"],),
                )
                self.db.execute(
                    """INSERT INTO night_event_corpus.event_versions(event_id,version,payload)
                VALUES(%s,1,%s) ON CONFLICT DO NOTHING""",
                    (item["key"], Jsonb(item["payload"])),
                )
                self.db.execute(
                    """INSERT INTO night_event_corpus.source_refs
                (event_id,news_version_id,job_id,input_hash,evidence) VALUES(%s,%s,%s,%s,%s)
                ON CONFLICT DO NOTHING""",
                    (
                        item["key"],
                        job["news_version_id"],
                        job["id"],
                        job["input_hash"],
                        Jsonb(item["payload"]["facts"]),
                    ),
                )
            self.db.execute(
                """UPDATE night_event_corpus.jobs SET status=%s,result=%s,finished_at=now(),
            lease_token=NULL,lease_until=NULL,last_error=NULL WHERE id=%s AND lease_token=%s""",
                (result["status"], Jsonb(result), job["id"], job["lease_token"]),
            )

    def defer(self, job, reason, review=False, retry=False):
        status = (
            "needs_review"
            if review
            else ("retryable_failure" if retry and job["attempts"] < 3 else "failed")
        )
        if reason in {"deadline", "request_limit", "rub_limit", "stopping"}:
            status = "pending"
        self.db.execute(
            """UPDATE night_event_corpus.jobs SET status=%s,last_error=%s,
        attempts=CASE WHEN %s='pending' THEN greatest(attempts-1,0) ELSE attempts END,
        available_at=now()+interval '60 seconds',finished_at=CASE WHEN %s IN ('failed','needs_review') THEN now() ELSE NULL END,
        lease_token=NULL,lease_until=NULL WHERE id=%s AND lease_token=%s""",
            (status, reason, status, status, job["id"], job["lease_token"]),
        )

    def heartbeat(self, worker, pipeline, deadline, status, detail=None):
        self.db.execute(
            """INSERT INTO night_event_corpus.heartbeat(worker_id,pipeline,deadline,status,detail)
        VALUES(%s,%s,%s,%s,%s) ON CONFLICT(worker_id) DO UPDATE
        SET updated_at=now(),status=excluded.status,detail=excluded.detail,deadline=excluded.deadline""",
            (worker, pipeline, deadline, status, Jsonb(detail or {})),
        )

    def report(self):
        statuses = self.db.execute(
            "SELECT status,count(*) AS n FROM night_event_corpus.jobs GROUP BY status"
        ).fetchall()
        counts = self.db.execute("""SELECT
        (SELECT count(*) FROM public.news_input_versions) AS news_versions_total,
        (SELECT count(*) FROM night_event_corpus.events) AS unique_events,
        (SELECT count(*) FROM night_event_corpus.source_refs) AS source_links,
        (SELECT max(finished_at) FROM night_event_corpus.jobs WHERE status='completed') AS last_success_at,
        (SELECT min(created_at) FROM night_event_corpus.jobs WHERE status IN ('pending','retryable_failure')) AS oldest_pending_at,
        (SELECT count(*) FROM night_event_corpus.requests) AS llm_requests,
        (SELECT count(*) FROM night_event_corpus.requests WHERE status='unknown_spent') AS unknown_spent,
        (SELECT coalesce(sum(reserved_rub),0) FROM night_event_corpus.requests WHERE day=(now() AT TIME ZONE 'Europe/Moscow')::date) AS reserved_rub,
        (SELECT count(*) FROM night_event_corpus.requests WHERE reserved_rub IS NULL AND day=(now() AT TIME ZONE 'Europe/Moscow')::date) AS unpriced_requests
        """).fetchone()
        return {
            **counts,
            "statuses": {r["status"]: r["n"] for r in statuses},
            "dedup_algorithm": "exact-publication/1",
        }
