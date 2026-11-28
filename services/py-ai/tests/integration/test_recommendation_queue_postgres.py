import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fakes.recommendations import input_payload
from psycopg.types.json import Jsonb

from radar_ai.storage.recommendations import LeaseLost, RecommendationQueue
from radar_ai.workers.contracts import ProcessingResult
from radar_ai.workers.recommendations import Worker, WorkerSettings


def enqueue(queue, role="cfo", pipeline="test/1"):
    payload = input_payload()
    with queue.connect() as conn:
        raw = payload["news"]
        news_id = conn.execute(
            """
            INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
            VALUES(%s,'news-fulltext/1',%s,%s) RETURNING id
        """,
            (raw["id"], hashlib.sha256(json.dumps(raw).encode()).hexdigest(), Jsonb(raw)),
        ).fetchone()["id"]
        profile_id = conn.execute(
            """
            INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload)
            VALUES('U_1','test-profile/1',%s,%s) RETURNING id
        """,
            ("a" * 64, Jsonb(payload["company_profile"])),
        ).fetchone()["id"]
        return conn.execute(
            """
            INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version)
            VALUES(%s,%s,'U_1',%s,%s) RETURNING id
        """,
            (news_id, profile_id, role, pipeline),
        ).fetchone()["id"]


def settings(processor="success", **kwargs):
    return WorkerSettings(
        database_url="unused",
        ml_processor=f"fakes.recommendations:{processor}",
        ml_pipeline_version="test/1",
        worker_lease_seconds=3,
        worker_heartbeat_seconds=0.2,
        **kwargs,
    )


def test_worker_saves_candidate_and_no_published_insight(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    queue.check()
    job = enqueue(queue)
    worker = Worker(queue, settings(), Event())
    assert worker.run_once()
    assert not worker.run_once()
    with queue.connect() as conn:
        row = conn.execute("SELECT status,outcome,attempts FROM recommendation_jobs WHERE id=%s", (job,)).fetchone()
        assert row == {"status": "completed", "outcome": "candidate", "attempts": 1}
        candidate = conn.execute("SELECT payload FROM insight_candidates").fetchone()["payload"]
        assert candidate["facts"][0]["quote"] == "Последний абзац важен."
        assert candidate["role"] == "cfo"
        assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0
        assert conn.execute("SELECT count(*) AS n FROM insight_candidates").fetchone()["n"] == 1


def test_two_workers_and_stale_token(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    job = enqueue(queue)
    with ThreadPoolExecutor(max_workers=2) as executor:
        leases = list(executor.map(lambda _: queue.claim(), range(2)))
    assert sum(item is not None for item in leases) == 1
    first = next(item for item in leases if item is not None)
    queue.renew(first)
    with queue.connect() as conn:
        conn.execute("UPDATE recommendation_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=%s", (job,))
    second = queue.claim()
    assert first.token != second.token
    with pytest.raises(LeaseLost):
        queue.finish(first, ProcessingResult(outcome="not_relevant"))
    queue.finish(second, ProcessingResult(outcome="insufficient_data"))


def test_transient_failures_stop_after_three_attempts(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    job = enqueue(queue)
    worker = Worker(queue, settings("transient", worker_retry_delay_seconds=0), Event())
    for _ in range(3):
        assert worker.run_once()
    assert not worker.run_once()
    with queue.connect() as conn:
        row = conn.execute("SELECT status,attempts,last_error FROM recommendation_jobs WHERE id=%s", (job,)).fetchone()
        assert row == {"status": "failed", "attempts": 3, "last_error": "provider_timeout"}


def test_invalid_result_is_not_published_and_error_is_safe(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    job = enqueue(queue)
    assert Worker(queue, settings("bad_quote"), Event()).run_once()
    with queue.connect() as conn:
        row = conn.execute("SELECT status,last_error FROM recommendation_jobs WHERE id=%s", (job,)).fetchone()
        assert row == {"status": "failed", "last_error": "invalid_result"}
        assert conn.execute("SELECT count(*) AS n FROM insight_candidates").fetchone()["n"] == 0


def test_pipeline_filter_and_terminal_recovery(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    job = enqueue(queue, pipeline="different/1")
    assert queue.claim() is None
    other = RecommendationQueue(worker_db, "different/1", 3)
    with queue.connect() as conn:
        conn.execute("UPDATE recommendation_jobs SET max_attempts=1 WHERE id=%s", (job,))
    assert other.claim() is not None
    with queue.connect() as conn:
        conn.execute("UPDATE recommendation_jobs SET lease_expires_at=now()-interval '1 second' WHERE id=%s", (job,))
    assert other.claim() is None
    with queue.connect() as conn:
        assert (
            conn.execute("SELECT status FROM recommendation_jobs WHERE id=%s", (job,)).fetchone()["status"] == "failed"
        )


def test_heartbeat_keeps_long_processor_lease(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    job = enqueue(queue)
    # The fake sleeps 10s; timeout exceeds the original 3s lease and must still finish with a safe failure.
    worker = Worker(queue, settings("slow", worker_job_timeout_seconds=3.5, worker_retry_delay_seconds=0), Event())
    assert worker.run_once()
    with queue.connect() as conn:
        row = conn.execute("SELECT status,last_error FROM recommendation_jobs WHERE id=%s", (job,)).fetchone()
        assert row == {"status": "queued", "last_error": "processor_timeout"}


def add_job(queue, first_job, role, priority):
    """Another role for the same news/profile as first_job; priority>0 is an urgent (admin) job."""
    with queue.connect() as conn:
        ids = conn.execute(
            "SELECT news_input_version_id,company_profile_version_id FROM recommendation_jobs WHERE id=%s",
            (first_job,),
        ).fetchone()
        return conn.execute(
            """
            INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,
                pipeline_version,priority)
            VALUES(%s,%s,'U_1',%s,'test/1',%s) RETURNING id
        """,
            (ids["news_input_version_id"], ids["company_profile_version_id"], role, priority),
        ).fetchone()["id"]


def test_priority_and_main_lanes_never_take_each_others_jobs(worker_db):
    main = RecommendationQueue(worker_db, "test/1", 3, "main")
    urgent = RecommendationQueue(worker_db, "test/1", 3, "priority")
    main.check()
    background = enqueue(main, role="cfo")
    admin = add_job(main, background, "owner", 1)
    # Both lanes claim at the same time: each gets its own job.
    with ThreadPoolExecutor(max_workers=2) as executor:
        urgent_lease, main_lease = executor.map(lambda q: q.claim(), [urgent, main])
    assert urgent_lease.job_id == admin and main_lease.job_id == background
    assert urgent.claim() is None and main.claim() is None


def test_lane_all_takes_urgent_jobs_first(worker_db):
    queue = RecommendationQueue(worker_db, "test/1", 3)
    background = enqueue(queue, role="cfo")
    admin = add_job(queue, background, "owner", 1)
    assert queue.claim().job_id == admin
    assert queue.claim().job_id == background
    with pytest.raises(ValueError):
        RecommendationQueue(worker_db, "test/1", 3, "other")
