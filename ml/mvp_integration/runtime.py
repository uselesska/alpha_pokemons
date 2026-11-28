"""Bounded inference workers and delegated local-demo publication loop.

Processes: the regular queue worker (one job at a time), the common background
stage, and — unless ML_PRIORITY_LANE=0 — an urgent-lane worker for admin checks.
The urgent lane claims only priority>0 jobs and has its own dispatch guard, so an
admin check runs in parallel with the regular queue instead of waiting behind it.
"""

import logging
import os
import signal
import subprocess
import sys
from threading import Event

import psycopg
from psycopg.rows import dict_row

from ml.mvp_integration.autonomous import publish_candidate

LOG = logging.getLogger(__name__)
USED_MACRO = (
    "coalesce((({c}.payload #>> '{{ml_payload,discovery,used_macro}}'))::boolean,false)"
)


MACRO_PUBLISHED = f"""EXISTS (SELECT 1 FROM current_insights i
    JOIN recommendation_jobs j2 ON j2.news_input_version_id=i.news_version_id
      AND j2.company_id=i.company_id AND j2.role=i.role
    JOIN insight_candidates c2 ON c2.job_id=j2.id
    WHERE i.company_id=%s AND i.role=%s AND i.status='published'
    AND c2.id<>%s AND {USED_MACRO.format(c="c2")}
    AND i.created_at>now()-interval '7 days')"""


def publishable_candidates(conn):
    """Candidates the delegated loop may try now, with their quota inputs."""
    return conn.execute(
        f"""SELECT c.id,j.company_id,j.role,{USED_MACRO.format(c="c")} AS used_macro
        FROM insight_candidates c
        JOIN recommendation_jobs j ON j.id=c.job_id
        JOIN current_news_inputs n ON n.id=j.news_input_version_id
        WHERE c.verification_status='review_required'
        ORDER BY c.id"""
    ).fetchall()


def publish_one(conn, row, publish=None):
    """Publish one candidate unless it would be a second macro card this week.

    The weekly economy-wide quota is checked at selection, but two jobs can be
    ready at the same time, or both end on a macro channel. Here the check is
    authoritative: under the feed context's lock, re-read the published cards
    and keep a second macro card review_required for an explicit decision.
    """
    publish = publish or publish_candidate
    with conn.transaction():
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",
            (row["company_id"] + ":" + row["role"],),
        )
        if (
            row["used_macro"]
            and conn.execute(
                "SELECT " + MACRO_PUBLISHED + " AS taken",
                (row["company_id"], row["role"], row["id"]),
            ).fetchone()["taken"]
        ):
            return None
        return publish(conn, row["id"])


def worker_envs(env):
    """Environment of each recommendation worker process, keyed by lane."""
    if os.environ.get("ML_PRIORITY_LANE", "1") == "0":
        return {"all": dict(env, WORKER_LANE="all", ML_LANE="main")}
    return {
        "main": dict(env, WORKER_LANE="main", ML_LANE="main"),
        "priority": dict(env, WORKER_LANE="priority", ML_LANE="priority"),
    }


def stop_process(process, timeout):
    process.terminate()
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main():
    logging.basicConfig(level=logging.INFO)
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    env = dict(
        os.environ,
        ML_PROCESSOR="ml.mvp_integration.bounded_inference:process",
        ML_PIPELINE_VERSION="fulltext-role-alfa/2",
        WORKER_JOB_TIMEOUT_SECONDS="900",
    )
    workers = {
        name: subprocess.Popen(
            [sys.executable, "-m", "radar_ai.workers.recommendations"], env=lane_env
        )
        for name, lane_env in worker_envs(env).items()
    }
    common = subprocess.Popen(
        [sys.executable, "-m", "ml.mvp_integration.background"],
        env=dict(env, ML_LANE="main"),
    )
    try:
        while not stop.is_set():
            for name, worker in workers.items():
                if worker.poll() is not None:
                    raise RuntimeError(
                        "worker_stopped"
                        if name != "priority"
                        else "priority_worker_stopped"
                    )
            if common.poll() is not None:
                raise RuntimeError("common_worker_stopped")
            with psycopg.connect(
                os.environ["DATABASE_URL"], row_factory=dict_row
            ) as conn:
                rows = publishable_candidates(conn)
                for row in rows:
                    try:
                        published = publish_one(conn, row)
                        conn.commit()
                        if published is None:
                            continue  # held by the weekly macro quota
                        LOG.info(
                            "candidate=%s delegated_publication=completed", row["id"]
                        )
                    except (ValueError, OSError, KeyError):
                        conn.rollback()
                        LOG.warning(
                            "candidate=%s delegated_publication=validation_failed",
                            row["id"],
                        )
            stop.wait(3)
    finally:
        stop_process(common, 35)
        for worker in workers.values():
            stop_process(worker, 5)


if __name__ == "__main__":
    main()
