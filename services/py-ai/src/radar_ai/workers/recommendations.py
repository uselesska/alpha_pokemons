"""Consume company/role recommendation jobs: python -m radar_ai.workers.recommendations."""

import argparse
import logging
import signal
from threading import Event
from typing import Literal

import psycopg
from pydantic import Field, ValidationError, model_validator
from pydantic_settings import BaseSettings

from radar_ai.storage.recommendations import LeaseLost, RecommendationQueue
from radar_ai.workers.contracts import RecommendationInput
from radar_ai.workers.processing import ProcessingFailure, WorkerStopping, load_processor, process_job

LOG = logging.getLogger("radar.worker")


class WorkerSettings(BaseSettings):
    database_url: str = Field(pattern=r"\S")
    ml_processor: str = ""
    ml_pipeline_version: str = ""
    worker_poll_seconds: float = Field(default=2, ge=0.1, le=60)
    worker_lease_seconds: int = Field(default=60, ge=3, le=600)
    worker_heartbeat_seconds: float = Field(default=15, ge=0.1)
    worker_job_timeout_seconds: float = Field(default=120, ge=0.1, le=1800)
    worker_retry_delay_seconds: int = Field(default=5, ge=0, le=86400)
    # main — обычная очередь, priority — срочные расчёты (отдельный процесс, параллельно main), all — всё подряд.
    worker_lane: Literal["all", "main", "priority"] = "all"

    @model_validator(mode="after")
    def heartbeat_fits_lease(self):
        if self.worker_heartbeat_seconds >= self.worker_lease_seconds / 2:
            raise ValueError("heartbeat must be shorter than half the lease")
        if not self.ml_processor.strip() or not self.ml_pipeline_version.strip():
            raise ValueError("ML_PROCESSOR and ML_PIPELINE_VERSION must be explicitly configured")
        return self


class Worker:
    def __init__(self, queue, settings: WorkerSettings, stop: Event):
        self.queue, self.settings, self.stop = queue, settings, stop

    def run_once(self):
        lease = self.queue.claim()
        if lease is None:
            return False
        try:
            job = RecommendationInput.model_validate(lease.payload)
            result = process_job(
                job,
                spec=self.settings.ml_processor,
                timeout=self.settings.worker_job_timeout_seconds,
                heartbeat_seconds=self.settings.worker_heartbeat_seconds,
                renew=lambda: self.queue.renew(lease),
                stop=self.stop,
            )
            if self.stop.is_set():
                raise WorkerStopping()
            self.queue.finish(lease, result)
            LOG.info("job=%s state=completed outcome=%s", lease.job_id, result.outcome)
        except ValidationError:
            self.queue.fail(lease, "invalid_input")
            LOG.warning("job=%s state=failed code=invalid_input", lease.job_id)
        except ProcessingFailure as error:
            self.queue.fail(
                lease, error.code, retryable=error.retryable, delay_seconds=self.settings.worker_retry_delay_seconds
            )
            LOG.warning("job=%s code=%s retryable=%s", lease.job_id, error.code, error.retryable)
        except WorkerStopping:
            self.queue.fail(lease, "worker_stopping", retryable=True, delay_seconds=0)
            LOG.info("job=%s state=stopping", lease.job_id)
        except LeaseLost:
            LOG.warning("job=%s code=lease_lost", lease.job_id)
        # A DB/network failure leaves a lease for recovery. Never commit a guessed result.
        return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="claim at most one job, then exit")
    parser.add_argument("--check", action="store_true", help="validate processor import and DB without claiming jobs")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        settings = WorkerSettings()
        load_processor(settings.ml_processor)
    except Exception:  # noqa: BLE001 -- plugin import/config errors must not leak credentials
        # Pydantic errors can contain input values; don't print settings or the raw exception.
        LOG.error("code=worker_configuration_error; configure ML_PROCESSOR, ML_PIPELINE_VERSION and DATABASE_URL")
        return 2
    queue = RecommendationQueue(
        settings.database_url, settings.ml_pipeline_version, settings.worker_lease_seconds, settings.worker_lane
    )
    try:
        queue.check()
    except psycopg.Error:
        LOG.error("code=database_unavailable_or_unmigrated")
        return 2
    if args.check:
        LOG.info("worker configuration and database ready; no jobs claimed")
        return 0
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    worker = Worker(queue, settings, stop)
    while not stop.is_set():
        try:
            worked = worker.run_once()
        except LeaseLost:
            LOG.warning("code=lease_lost")
            worked = True
        except psycopg.Error:
            LOG.error("code=database_unavailable")
            if args.once:
                return 1
            stop.wait(settings.worker_poll_seconds)
            continue
        if args.once:
            return 0
        if not worked:
            stop.wait(settings.worker_poll_seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
