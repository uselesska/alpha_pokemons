"""Single bounded inference worker and delegated local-demo publication loop."""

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


def publishable_candidates(conn):
    """Candidates the delegated loop may publish now.

    The weekly economy-wide quota is checked at selection, but two jobs selected
    as specific can both end on a macro channel, and a slot looks free between a
    job's end and its card's publication. The authoritative check is here: a
    second macro card for a company and role within 7 days is not published
    automatically and stays review_required for an explicit decision.
    """
    return conn.execute(
        f"""SELECT c.id FROM insight_candidates c
        JOIN recommendation_jobs j ON j.id=c.job_id
        JOIN current_news_inputs n ON n.id=j.news_input_version_id
        WHERE c.verification_status='review_required'
        AND NOT ({USED_MACRO.format(c="c")} AND EXISTS (
          SELECT 1 FROM insights i
          JOIN recommendation_jobs j2 ON j2.news_input_version_id=i.news_version_id
            AND j2.company_id=i.company_id AND j2.role=i.role
          JOIN insight_candidates c2 ON c2.job_id=j2.id
          WHERE i.company_id=j.company_id AND i.role=j.role AND i.status='published'
          AND c2.id<>c.id AND {USED_MACRO.format(c="c2")}
          AND i.created_at>now()-interval '7 days'))
        ORDER BY c.id"""
    ).fetchall()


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
    worker = subprocess.Popen(
        [sys.executable, "-m", "radar_ai.workers.recommendations"], env=env
    )
    common = subprocess.Popen(
        [sys.executable, "-m", "ml.mvp_integration.background"], env=env
    )
    try:
        while not stop.is_set():
            if worker.poll() is not None:
                raise RuntimeError("worker_stopped")
            if common.poll() is not None:
                raise RuntimeError("common_worker_stopped")
            with psycopg.connect(
                os.environ["DATABASE_URL"], row_factory=dict_row
            ) as conn:
                rows = publishable_candidates(conn)
                for row in rows:
                    try:
                        publish_candidate(conn, row["id"])
                        conn.commit()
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
        common.terminate()
        try:
            common.wait(timeout=35)
        except subprocess.TimeoutExpired:
            common.kill()
            common.wait()
        worker.terminate()
        try:
            worker.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()


if __name__ == "__main__":
    main()
