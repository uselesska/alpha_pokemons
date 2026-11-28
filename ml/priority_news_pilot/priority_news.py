"""Isolated manual-news pilot using the RADAR corpus and card pipeline."""

import hmac
import json
import logging
import os
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import UTC, datetime
from threading import Event, Thread
from urllib.parse import urlsplit

import psycopg
from fastapi import FastAPI, Header, HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator

from ml.fulltext_recommendations import MODEL
from ml.fulltext_recommendations.contracts import News
from ml.mvp_integration.autonomous import publish_candidate
from ml.mvp_integration.bounded_inference import BoundedInference
from ml.mvp_integration.corpus_events import build
from ml.mvp_integration.intake import submit
from ml.mvp_integration.processor import process_with
from ml.night_event_corpus.pipeline import pipeline_id, run_pipeline
from ml.semantic_feed_v1.semantic import fingerprint
from radar_ai.workers.contracts import ProcessingResult, RecommendationInput, Role
from radar_ai.workers.processing import ProcessorContext

LOG = logging.getLogger("priority_news")
WORKER_LOCK = 1979112701
GATEWAY_LOCK = 1979112702
CORPUS_PIPELINE = "priority-low/" + pipeline_id(MODEL, MODEL)
CARD_PIPELINE = "fulltext-role-alfa/2"


def connect():
    conn = psycopg.connect(
        os.environ["DATABASE_URL"], row_factory=dict_row, connect_timeout=5
    )
    if conn.info.dbname != "radar_priority_news_pilot":
        conn.close()
        raise RuntimeError("priority_pilot_database_required")
    return conn


def migrate():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS priority_news.jobs (
                id text PRIMARY KEY, submission jsonb NOT NULL,
                status text NOT NULL DEFAULT 'queued',
                stage text NOT NULL DEFAULT 'queued',
                priority integer NOT NULL DEFAULT 100,
                news_version_id bigint, insight_id text, event_count integer,
                error text, created_at timestamptz NOT NULL DEFAULT now(),
                started_at timestamptz, finished_at timestamptz
            )
        """)


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source_url: str = Field(max_length=2048)
    title: str = Field(min_length=3, max_length=500)
    text: str = Field(min_length=80, max_length=12000)
    published_at: AwareDatetime
    company_id: str = Field(pattern=r"^U_[0-9]+$")
    role: Role

    @field_validator("source_url")
    @classmethod
    def source(cls, value):
        url = urlsplit(value)
        if url.scheme not in {"https", "http"} or not url.hostname or url.username is not None:
            raise ValueError("source_http_url_required")
        return value


def authorize(value):
    expected = os.environ.get("PRIORITY_TOKEN", "")
    if not expected or not hmac.compare_digest(value or "", "Bearer " + expected):
        raise HTTPException(401, "pilot_access_required")


def claim():
    with connect() as conn:
        return conn.execute("""
            WITH next_job AS (
                SELECT id FROM priority_news.jobs WHERE status='queued'
                ORDER BY priority DESC, created_at, id
                FOR UPDATE SKIP LOCKED LIMIT 1
            )
            UPDATE priority_news.jobs j
            SET status='running', stage='corpus', started_at=coalesce(started_at,now())
            FROM next_job WHERE j.id=next_job.id RETURNING j.*
        """).fetchone()


def stage(job_id, name):
    with connect() as conn:
        conn.execute("UPDATE priority_news.jobs SET stage=%s WHERE id=%s", (name, job_id))


@contextmanager
def gateway_slot(*, background=False):
    with connect() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (GATEWAY_LOCK,))
        if background and conn.execute("""
            SELECT 1 FROM priority_news.jobs
            WHERE priority>0 AND status IN ('queued','running') LIMIT 1
        """).fetchone():
            yield False
        else:
            yield True


class PilotInference(BoundedInference):
    def __init__(self, job, stop):
        super().__init__(ProcessorContext(time.monotonic() + 1200, stop), allowed=True)
        self.job = job
        self.events = None

    def prepared_events(self, news):
        return self.events

    def prepared_assessment(self, item, event, observed, match=None):
        return None

    def complete(self, body):
        if self.events is not None:
            system = body["messages"][0]["content"]
            name = body.get("response_format", {}).get("json_schema", {}).get("name", "")
            stage(self.job["id"], "semantic" if name == "semantic_decision" else (
                "analyst" if "Fulltext Analyst" in system else "critic"
            ))
        with gateway_slot(background=self.job["priority"] == 0) as granted:
            if not granted:
                raise BackgroundYield()
            return super().complete(body)


class BackgroundYield(Exception):
    pass


def recommendation(job):
    data = Submission.model_validate(job["submission"])
    identity = fingerprint([data.source_url, data.title, data.text, data.published_at.isoformat()])
    news = News(
        schema_version="news-fulltext/1", id="manual_" + identity[:12], source_id="manual",
        url=data.source_url, title=data.title, body=data.text,
        published_at=data.published_at.isoformat(), date_guessed=False, categories=[],
        text_origin="article",
    )
    with connect() as conn:
        profile = conn.execute("""
            SELECT payload FROM company_profile_versions WHERE company_id=%s
            ORDER BY id DESC LIMIT 1
        """, (data.company_id,)).fetchone()
        rec_id = submit(conn, news, profile["payload"], data.role, CARD_PIPELINE)
        row = conn.execute("""
            SELECT j.id AS job_id,j.company_id,j.role,j.pipeline_version,j.news_input_version_id,
                   j.company_profile_version_id,p.schema_version AS profile_schema_version,
                   n.payload AS news,p.payload AS company_profile
            FROM recommendation_jobs j JOIN news_input_versions n ON n.id=j.news_input_version_id
            JOIN company_profile_versions p ON p.id=j.company_profile_version_id WHERE j.id=%s
        """, (rec_id,)).fetchone()
        conn.execute("""
            UPDATE priority_news.jobs SET news_version_id=%s WHERE id=%s
        """, (row["news_input_version_id"], job["id"]))
    return news, {"schema_version": "recommendation-input/1", **row}


def corpus_events(news, version, inference):
    with connect() as conn:
        cached = conn.execute("""
            SELECT result FROM night_event_corpus.jobs WHERE news_version_id=%s AND pipeline=%s
              AND status IN ('completed','skipped','insufficient','quarantined')
        """, (version, CORPUS_PIPELINE)).fetchone()
    if cached:
        return cached["result"]["events"]

    def infer(spec):
        return json.loads(inference.complete({
            "model": MODEL, "temperature": 0, "stream": False, "max_tokens": 20000,
            "reasoning_effort": "low", "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": spec["system"]},
                {"role": "user", "content": json.dumps(
                    {"schema": spec["schema"], "source": spec["input"]}, ensure_ascii=False
                )},
            ],
        }))

    result = run_pipeline(news, version, infer, MODEL, MODEL, inference.context.cancelled.is_set)
    with connect() as conn:
        corpus = conn.execute("""
            INSERT INTO night_event_corpus.jobs(news_version_id,pipeline,input_hash,status,result,finished_at)
            SELECT id,%s,input_hash,%s,%s,now() FROM news_input_versions WHERE id=%s
            RETURNING id,input_hash
        """, (CORPUS_PIPELINE, result["status"], Jsonb(result), version)).fetchone()
        for item in result["events"]:
            key, payload = item["key"], item["payload"]
            conn.execute("INSERT INTO night_event_corpus.events(id) VALUES(%s) ON CONFLICT DO NOTHING", (key,))
            conn.execute("""
                INSERT INTO night_event_corpus.event_versions(event_id,version,payload)
                VALUES (%s,1,%s) ON CONFLICT DO NOTHING
            """, (key, Jsonb(payload)))
            conn.execute("""
                INSERT INTO night_event_corpus.source_refs(event_id,news_version_id,job_id,input_hash,evidence)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING
            """, (key, version, corpus["id"], corpus["input_hash"], Jsonb(payload["facts"])))
    return result["events"]


def finish(job_id, payload, result, event_count):
    with connect() as conn:
        card_id = None
        if result.candidate:
            candidate = conn.execute("""
                INSERT INTO insight_candidates(job_id,company_id,payload) VALUES(%s,%s,%s)
                ON CONFLICT (job_id) DO UPDATE SET job_id=EXCLUDED.job_id RETURNING id
            """, (payload["job_id"], payload["company_id"], Jsonb(result.candidate))).fetchone()
            card_id = publish_candidate(conn, candidate["id"])
        conn.execute("""
            UPDATE recommendation_jobs SET status='completed',outcome=%s,finished_at=now()
            WHERE id=%s AND status='queued'
        """, (result.outcome, payload["job_id"]))
        ending = "published" if card_id else ("no_events" if not event_count else result.outcome)
        conn.execute("""
            UPDATE priority_news.jobs SET status='completed',stage=%s,event_count=%s,insight_id=%s,finished_at=now()
            WHERE id=%s
        """, (ending, event_count, card_id, job_id))


def process(job, stop):
    news, payload = recommendation(job)
    inference = PilotInference(job, stop)
    try:
        native = corpus_events(news, payload["news_input_version_id"], inference)
        inference.events = [e for item in native if (e := build(item["payload"], news, item["key"]))]
        with connect() as conn:
            conn.execute("UPDATE priority_news.jobs SET event_count=%s WHERE id=%s", (len(inference.events), job["id"]))
        if inference.events:
            stage(job["id"], "semantic")
            output = process_with(payload, inference.context, inference)
        else:
            output = {"outcome": "insufficient_data"}
        result = ProcessingResult.model_validate(output).validate_for(RecommendationInput.model_validate(payload))
        finish(job["id"], payload, result, len(inference.events))
    finally:
        inference.close()


def work(stop):
    with connect() as owner:
        if not owner.execute("SELECT pg_try_advisory_lock(%s) AS ok", (WORKER_LOCK,)).fetchone()["ok"]:
            LOG.error("priority worker already active")
            return
        owner.execute("UPDATE priority_news.jobs SET status='queued' WHERE status='running'")
        owner.commit()
        while not stop.is_set():
            owner.execute("SELECT 1")
            owner.commit()
            job = claim()
            if job is None:
                stop.wait(0.5)
                continue
            try:
                process(job, stop)
            except BackgroundYield:
                with connect() as conn:
                    conn.execute("UPDATE priority_news.jobs SET status='queued' WHERE id=%s", (job["id"],))
            except Exception as error:
                code = getattr(error, "code", None) or str(error)
                allowed = {
                    "semantic_attempt_limit", "paid_attempt_requires_reconciliation",
                    "gateway_http_error", "gateway_timeout", "gateway_invalid_response",
                    "deadline_or_cancellation", "processor_error", "frozen_profile_mismatch",
                    "superseded_news_version", "ml_validation_failed",
                }
                safe = code if code in allowed else type(error).__name__
                LOG.warning("job=%s failed code=%s", job["id"], safe)
                with connect() as conn:
                    conn.execute("""
                        UPDATE priority_news.jobs SET status='failed',error=%s,finished_at=now() WHERE id=%s
                    """, (safe, job["id"]))


@asynccontextmanager
async def lifespan(_):
    migrate()
    stop = Event()
    worker = Thread(target=work, args=(stop,), daemon=True)
    worker.start()
    yield {"worker": worker}
    stop.set()
    worker.join(timeout=2)


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    with connect() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok", "database": "radar_priority_news_pilot"}


@app.post("/priority-news", status_code=202)
def enqueue(submission: Submission, authorization: str | None = Header(default=None)):
    authorize(authorization)
    data = submission.model_dump(mode="json")
    key = fingerprint(data)
    with connect() as conn:
        if not conn.execute("SELECT 1 FROM company_profile_versions WHERE company_id=%s", (submission.company_id,)).fetchone():
            raise HTTPException(404, "company_profile_not_found")
        conn.execute("""
            INSERT INTO priority_news.jobs(id,submission) VALUES(%s,%s) ON CONFLICT (id) DO NOTHING
        """, (key, Jsonb(data)))
    return {"id": key}


@app.get("/priority-news/{job_id}")
def status(job_id: str, authorization: str | None = Header(default=None)):
    authorize(authorization)
    with connect() as conn:
        row = conn.execute("""
            SELECT j.id,j.status,j.stage,j.insight_id,j.event_count,j.error,j.created_at,j.started_at,j.finished_at,
                   j.submission->>'role' AS role, i.card
            FROM priority_news.jobs j LEFT JOIN public.current_insights i ON i.id=j.insight_id
            WHERE j.id=%s
        """, (job_id,)).fetchone()
    if not row:
        raise HTTPException(404, "job_not_found")
    return row
