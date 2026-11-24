"""Independent extraction and batch matching worker."""

import argparse
import json
import os
import signal
import threading
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError

from .batch import Batch
from .contracts import News
from .database import target_database
from .gateway import Gateway
from .pipeline import pipeline_id, run_pipeline
from .store import Blocked, Store

STOP = threading.Event()


def emit(event, **fields):
    print(
        json.dumps(
            {"at": datetime.now(UTC).isoformat(), "event": event, **fields}, default=str
        ),
        flush=True,
    )


def deadline_value(value):
    deadline = datetime.fromisoformat(value)
    if deadline.utcoffset() is None:
        raise ValueError("deadline_timezone_required")
    return deadline


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=["migrate", "once", "continuous", "status", "health", "events"],
    )
    args = parser.parse_args()
    store = Store(os.environ["NIGHT_DATABASE_URL"])
    try:
        if args.command == "migrate":
            store.migrate()
            emit("migration_complete")
            return
        if args.command == "status":
            emit("status", **store.report())
            return
        if args.command == "events":
            rows = store.db.execute("""SELECT e.id,v.version,v.payload,r.news_version_id,r.input_hash,
            n.payload->>'url' AS source_url,r.evidence,r.verification
            FROM night_event_corpus.events e JOIN night_event_corpus.event_versions v ON v.event_id=e.id
            JOIN night_event_corpus.source_refs r ON r.event_id=v.event_id AND r.event_version=v.version
            JOIN public.news_input_versions n ON n.id=r.news_version_id ORDER BY e.created_at DESC LIMIT 20""").fetchall()
            emit("events", rows=rows)
            return
        if args.command == "health":
            row = store.db.execute("""SELECT status, updated_at > now()
                - CASE WHEN status='matching' THEN interval '240 seconds' ELSE interval '180 seconds' END AS fresh,
            deadline > now() AS before_deadline FROM night_event_corpus.heartbeat ORDER BY updated_at DESC LIMIT 1""").fetchone()
            if not row or (
                row["before_deadline"]
                and (
                    not row["fresh"]
                    or row["status"] not in {"running", "idle", "matching"}
                )
            ):
                raise SystemExit(1)
            return
        if os.environ.get("NIGHT_ENABLED", "0") != "1":
            emit("disabled")
            return
        deadline = deadline_value(os.environ["NIGHT_STOP_AT"])
        light_model = os.environ.get("NIGHT_LIGHT_MODEL", "google/gemma-4-26b-a4b-it")
        extract_model = os.environ.get("NIGHT_EXTRACT_MODEL", "z-ai/glm-5.3-flash")
        pipeline = pipeline_id(light_model, extract_model)
        worker_id = os.environ.get("NIGHT_WORKER_ID", "night-" + str(uuid.uuid4()))
        max_requests = int(os.environ.get("NIGHT_MAX_REQUESTS", "100"))
        if not 0 <= max_requests <= 1000:
            raise ValueError("invalid_request_limit")
        max_jobs = int(os.environ.get("NIGHT_MAX_JOBS", "1000"))
        if max_jobs < 1:
            raise ValueError("invalid_max_jobs")
        key_file = Path(os.environ["NIGHT_LLM_API_KEY_FILE"])
        key = key_file.read_text().strip()
        if not key:
            raise ValueError("empty_api_key")
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: STOP.set())

        # A wall-clock alarm bounds even a server that drips HTTP bytes indefinitely.
        def deadline_signal(*_):
            STOP.set()
            raise InterruptedError("deadline")

        signal.signal(signal.SIGALRM, deadline_signal)
        remaining = (deadline - datetime.now(UTC)).total_seconds()
        if remaining <= 0:
            emit("deadline_already_passed", deadline=deadline)
            return
        match_lock = store.db.execute(
            "SELECT pg_try_advisory_lock(747102, 2) AS acquired"
        )
        if not match_lock.fetchone()["acquired"]:
            emit("blocked", reason="shared_gateway_in_use")
            return
        signal.setitimer(signal.ITIMER_REAL, remaining)
        count = 0
        reason = "finished"
        store.heartbeat(worker_id, pipeline, deadline, "running")
        emit(
            "started",
            worker_id=worker_id,
            pipeline=pipeline,
            deadline=deadline,
            max_requests=max_requests,
            unpriced=os.environ.get("NIGHT_ALLOW_UNPRICED", "0") == "1",
        )
        batch = None
        try:
            age_days = int(os.environ.get("NIGHT_BACKFILL_DAYS", "30"))
            batch_id = os.environ.get("NIGHT_BATCH_ID")
            if target_database() == "radar" and not batch_id:
                raise ValueError("production_batch_required")
            batch = (
                Batch(
                    store,
                    pipeline,
                    batch_id,
                    os.environ["NIGHT_MATCH_STATE_DIR"],
                    age_days,
                )
                if batch_id
                else None
            )
            while (
                not STOP.is_set() and datetime.now(UTC) < deadline and count < max_jobs
            ):
                if batch is None:
                    store.enqueue(pipeline, age_days=age_days)
                job = store.claim(pipeline, batch.ids if batch else None)
                store.heartbeat(
                    worker_id, pipeline, deadline, "running" if job else "idle"
                )
                if not job:
                    if args.command == "once" or (
                        batch and not batch.state()["unfinished"]
                    ):
                        break
                    STOP.wait(10)
                    continue
                gateway = None
                source_validated = False
                try:
                    news = News.model_validate(job["payload"])
                    source_validated = True

                    def price(name):
                        value = os.environ.get(name, "")
                        if not value:
                            return None
                        number = Decimal(value)
                        if not number.is_finite() or number < 0:
                            raise ValueError("invalid_pricing")
                        return number

                    gateway = Gateway(
                        store,
                        job,
                        base_url=os.environ["NIGHT_LLM_BASE_URL"],
                        key=key,
                        deadline=deadline,
                        max_requests=max_requests,
                        allow_unpriced=os.environ.get("NIGHT_ALLOW_UNPRICED", "0")
                        == "1",
                        input_rub_per_million=price("NIGHT_INPUT_RUB_PER_MILLION"),
                        output_rub_per_million=price("NIGHT_OUTPUT_RUB_PER_MILLION"),
                    )
                    result = run_pipeline(
                        news,
                        job["news_version_id"],
                        gateway,
                        light_model,
                        extract_model,
                        STOP.is_set,
                    )
                    store.finish(job, result)
                    emit(
                        "job_finished",
                        job_id=job["id"],
                        news_version_id=job["news_version_id"],
                        status=result["status"],
                        events=len(result["events"]),
                        rejected=len(result["rejected"]),
                    )
                except ValidationError:
                    if source_validated:
                        store.defer(job, "invalid_model_schema")
                        emit(
                            "job_error",
                            job_id=job["id"],
                            error_type="invalid_model_schema",
                        )
                    else:
                        store.finish(
                            job,
                            {
                                "status": "quarantined",
                                "events": [],
                                "reasons": ["invalid_source_schema"],
                            },
                        )
                        emit("quarantined", job_id=job["id"])
                except Blocked as exc:
                    reason = str(exc)
                    store.defer(
                        job, reason, review=reason.startswith(("cached_", "http_"))
                    )
                    emit("blocked", job_id=job["id"], reason=reason)
                    if reason in {
                        "deadline",
                        "request_limit",
                        "rub_limit",
                        "unverified_pricing",
                    } or (
                        target_database() == "radar"
                        and reason in {"http_401", "http_402", "http_403", "http_429"}
                    ):
                        break
                except InterruptedError:
                    reason = "deadline" if datetime.now(UTC) >= deadline else "stopping"
                    store.defer(job, reason)
                    break
                except Exception as exc:  # noqa: BLE001 -- isolate a bad publication, log only its error type
                    # Type only: exception text may contain a URL or a credential.
                    store.defer(job, "processing_" + type(exc).__name__)
                    emit("job_error", job_id=job["id"], error_type=type(exc).__name__)
                finally:
                    if gateway:
                        gateway.close()
                count += 1
            if batch:
                store.heartbeat(worker_id, pipeline, deadline, "matching")

                def report_progress(event, **fields):
                    if event == "batch_pair_reviewed":
                        store.heartbeat(worker_id, pipeline, deadline, "matching")
                    emit(event, **fields)

                batch.report(
                    gateway_key=key, emit=report_progress, stopping=STOP.is_set
                )
        except InterruptedError:
            reason = "deadline" if datetime.now(UTC) >= deadline else "stopping"
            if batch:
                emit("batch_partial", **batch.state(), reason=reason)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            store.heartbeat(
                worker_id, pipeline, deadline, "stopped", {"reason": reason}
            )
            emit("stopped", reason=reason, **store.report())
    finally:
        store.close()


if __name__ == "__main__":
    main()
