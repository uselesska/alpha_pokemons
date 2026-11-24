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
                rows = conn.execute(
                    """SELECT c.id FROM insight_candidates c
                    JOIN recommendation_jobs j ON j.id=c.job_id
                    JOIN current_news_inputs n ON n.id=j.news_input_version_id
                    WHERE c.verification_status='review_required' ORDER BY c.id"""
                ).fetchall()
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
