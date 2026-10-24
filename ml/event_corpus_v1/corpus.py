"""Immutable record history and atomic JSONL views for one sequential writer."""

import hashlib
import json
import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ml.news_events_v1.contracts import Extraction, NewsEvent, Processing
from ml.news_events_v1.extractor import MODEL, request
from ml.news_events_v1.pipeline import assemble, write_json
from ml.workflow_inspector_v1.inspector import clean, validate_content

from .locking import writer_lock

ROOT = Path(__file__).resolve().parents[2]
STORAGE = ROOT / "ml/.scratch/event-corpus"
VALIDATOR = "evidence/2-year-ranges"
FEATURES = "gazetteer/1"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def now():
    return datetime.now(UTC).isoformat()


def request_schema(portable_numbers=False):
    schema = Extraction.model_json_schema()
    if portable_numbers:
        # Equivalent digit presence, including decoders that anchor JSON Schema patterns.
        schema["$defs"]["Fact"]["properties"]["numbers"]["items"]["pattern"] = (
            r"[\s\S]*\d[\s\S]*"
        )
    return schema


def configuration(
    model=MODEL,
    prompt="extract/3",
    revision="1",
    reasoning_effort=None,
    portable_numbers=False,
    max_tokens=2000,
):
    if max_tokens not in (2000, 4000, 8000):
        raise ValueError("supported output budgets are 2000, 4000 or 8000 tokens")
    if prompt not in ("extract/2", "extract/3") or not re.fullmatch(
        r"[A-Za-z0-9_-]{1,64}", revision
    ):
        raise ValueError("known prompt and safe revision required")
    text = (ROOT / f"ml/news_events_v1/prompts/extract-v{prompt[-1]}.txt").read_text(
        encoding="utf-8"
    )
    config = {
        "model": model,
        "prompt_version": prompt,
        "prompt_fingerprint": digest(text),
        "extractor_schema": "news-event/1",
        "schema_fingerprint": digest(request_schema(portable_numbers)),
        "validator_version": VALIDATOR,
        "revision": revision,
    }
    if reasoning_effort is not None:
        if reasoning_effort != "low":
            raise ValueError(
                "only the reviewed low reasoning configuration is supported"
            )
        config["reasoning_effort"] = reasoning_effort
    if portable_numbers:
        config["schema_variant"] = "portable-digit-pattern/1"
    if max_tokens != 2000:
        config["max_tokens"] = max_tokens
    return config


def body_for(news, config):
    if config.get("members"):
        raise ValueError("collections are read-only; process a member corpus")
    body = request(news)
    body["model"] = config["model"]
    if "max_tokens" in config:
        body["max_tokens"] = config["max_tokens"]
    if config.get("reasoning_effort"):
        body["reasoning_effort"] = config["reasoning_effort"]
    if config.get("schema_variant") == "portable-digit-pattern/1":
        body["response_format"]["json_schema"]["schema"] = request_schema(True)
    body["messages"][0]["content"] = (
        ROOT / f"ml/news_events_v1/prompts/extract-v{config['prompt_version'][-1]}.txt"
    ).read_text(encoding="utf-8")
    return body


class Corpus:
    def __init__(self, name, config, storage=STORAGE):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
            raise ValueError("safe corpus name required")
        self.path = Path(storage) / name
        self.path.mkdir(parents=True, exist_ok=True)
        self.config = config
        settings = self.path / "config.json"
        if (
            settings.exists()
            and json.loads(settings.read_text(encoding="utf-8")) != config
        ):
            raise ValueError("corpus configuration immutable; use a new corpus name")
        if not settings.exists():
            write_json(settings, config)
        self._keys = {}
        self.members = []
        for member in config.get("members", []):
            if member["config"].get("members"):
                raise ValueError("nested collections are unsupported")
            self.members.append(Corpus(member["name"], member["config"], storage))

    def key(self, news):
        source = digest(news.model_dump())
        if source not in self._keys:
            self._keys[source] = digest(
                [news.model_dump(), self.config, body_for(news, self.config)]
            )
        return self._keys[source]

    def get(self, news):
        if self.members:
            records = [r for member in self.members if (r := member.get(news))]
            if len(records) > 1:
                raise ValueError("collection cohorts must not overlap")
            return records[0] if records else None
        path = self.path / "records" / f"{self.key(news)}.json"
        if not path.exists():
            reservation = self.path / "reservations" / path.name
            if not reservation.exists():
                return None
            return {
                "news_id": news.id,
                "cache_key": self.key(news),
                "source": news.model_dump(),
                "status": "extraction_failed",
                "events": [],
                "error": "unknown_spent; explicit recovery/reprocess required",
                "config": self.config,
                "reservation": str(reservation.relative_to(ROOT))
                if reservation.is_relative_to(ROOT)
                else reservation.name,
            }
        record = json.loads(path.read_text(encoding="utf-8"))
        if (
            record["cache_key"] != self.key(news)
            or record["source"] != news.model_dump()
        ):
            raise ValueError("corrupt corpus source/key")
        # Enrichment changes do not invalidate paid extraction.
        for value in record["events"]:
            old = NewsEvent.model_validate(value)
            checked = assemble(
                news,
                Extraction.model_validate(
                    old.model_dump(include=set(Extraction.model_fields))
                ),
                old.processing,
            )
            value.update(checked.model_dump(mode="json"))
        record["feature_version"] = FEATURES
        return record

    def save(self, news, *, raw=None, telemetry=None, error=None, reason=None):
        telemetry = telemetry or {}
        if error == "ok":
            error = None
        usage = telemetry.get("usage") or {}
        processing = Processing(
            model=self.config["model"],
            prompt_version=self.config["prompt_version"],
            date_guessed=news.date_guessed,
            gateway=telemetry.get("gateway"),
            attempts=int(telemetry.get("attempt_id") is not None),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            latency_ms=telemetry.get("latency_seconds", 0) * 1000,
        )
        event, checks = (
            validate_content(news, raw, processing)
            if isinstance(raw, str)
            else (None, {})
        )
        status = (
            "insufficient_data"
            if event and event.status == "insufficient_data"
            else "extracted"
            if event
            else "extraction_failed"
        )
        record = clean(
            {
                "record_version": "event-corpus/1",
                "cache_key": self.key(news),
                "news_id": news.id,
                "source_fingerprint": digest(news.model_dump()),
                "raw_news_reference": f"data/news-snapshot/news.jsonl#{news.id}",
                "source": news.model_dump(),
                "config": self.config,
                "status": status,
                "events": [event.model_dump(mode="json")]
                if event and status == "extracted"
                else [],
                "abstention": event.model_dump(mode="json")
                if status == "insufficient_data"
                else None,
                "validation": checks,
                "provenance": [
                    {
                        "field": f.field,
                        "start": getattr(news, f.field).index(f.quote),
                        "end": getattr(news, f.field).index(f.quote) + len(f.quote),
                        "quote": f.quote,
                    }
                    for f in event.facts
                ]
                if event
                else [],
                "error": error if error else checks.get("error") if not event else None,
                "raw_response_path": telemetry.get("path"),
                "raw_response_fingerprint": digest(raw) if raw is not None else None,
                "usage": telemetry.get("usage"),
                "cost": usage.get("cost"),
                "cost_unit": "provider-reported, currency unverified"
                if usage.get("cost") is not None
                else None,
                "latency_seconds": telemetry.get("latency_seconds"),
                "attempt_id": telemetry.get("attempt_id"),
                "returned_model": telemetry.get("returned_model"),
                "finish_reason": telemetry.get("finish_reason"),
                "origin": telemetry.get("origin", "saved_response"),
                "feature_version": FEATURES,
                "created_at": now(),
                "reprocess_reason": reason,
            }
        )
        path = self.path / "records" / f"{record['cache_key']}.json"
        if path.exists():
            raise ValueError(
                "immutable record exists; reprocess requires a new revision"
            )
        write_json(path, record)
        return record

    def view(self, news, *, state="ready", cache_hits=0, new_inference=0, stop=None):
        records = []
        for source in news:
            record = self.get(source)
            records.append(
                record
                or {
                    "news_id": source.id,
                    "source": source.model_dump(),
                    "source_fingerprint": digest(source.model_dump()),
                    "status": "needs_reprocessing",
                    "events": [],
                    "config": self.config,
                }
            )
        temporary = self.path / "records.jsonl.tmp"
        temporary.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records),
            encoding="utf-8",
        )
        temporary.replace(self.path / "records.jsonl")
        manifest = {
            "name": self.path.name,
            "config": self.config,
            "feature_version": FEATURES,
            "snapshot_fingerprint": digest([n.model_dump() for n in news]),
            "total": len(news),
            "statuses": dict(Counter(r["status"] for r in records)),
            "state": state,
            "cache_hits": cache_hits,
            "new_inference": new_inference,
            "stop": stop,
            "updated_at": now(),
            "events": sum(len(r["events"]) for r in records),
        }
        write_json(self.path / "manifest.json", manifest)
        return manifest


def saved_responses(directory):
    """Reuse only byte-equivalent requests, including exact source and generation settings."""
    found = {}
    for path in sorted(Path(directory).glob("**/attempt-*.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            # A crash can truncate a raw file; its durable reservation remains spent.
            continue
        if isinstance(row, dict) and isinstance(row.get("request"), dict):
            row["path"] = str(path.relative_to(ROOT))
            found.setdefault(digest(row["request"]), row)
    return found


def recover_saved(corpus, news, recordings, reason):
    """Explicitly recover reserved attempts from an exact saved response, without inference."""
    if not reason or not reason.strip():
        raise ValueError("recovery reason required")
    recovered = 0
    with writer_lock(corpus.path / "writer.guard"):
        for source in news:
            record = corpus.get(source)
            row = recordings.get(digest(body_for(source, corpus.config)))
            if (
                record
                and record.get("reservation")
                and row
                and isinstance(row.get("response"), str)
            ):
                corpus.save(source, raw=row["response"], telemetry=row, reason=reason)
                recovered += 1
    return recovered


def batch(corpus, news, *, recordings=None, gateway=None, dry_run=False, reason=None):
    cached = sum(corpus.get(n) is not None for n in news)
    plan = {
        "total": len(news),
        "cache_hits": cached,
        "saved_response_hits": sum(
            corpus.get(n) is None
            and digest(body_for(n, corpus.config)) in (recordings or {})
            for n in news
        ),
        "missing_lead": sum(not n.lead.strip() for n in news),
    }
    if dry_run:
        return plan
    with writer_lock(corpus.path / "writer.guard"):
        hits, calls, stop = 0, 0, None
        for source in news:
            if corpus.get(source) is not None:
                hits += 1
                continue
            body = body_for(source, corpus.config)
            row = (recordings or {}).get(digest(body))
            if row is not None:
                corpus.save(
                    source,
                    raw=row.get("response"),
                    telemetry=row,
                    error=row.get("status") if not row.get("response") else None,
                    reason=reason,
                )
            elif gateway is not None:
                raw = None
                request_finished = False
                reservation = (
                    corpus.path / "reservations" / f"{corpus.key(source)}.json"
                )
                write_json(
                    reservation,
                    {
                        "news_id": source.id,
                        "created_at": now(),
                        "status": "unknown_spent",
                    },
                )
                try:
                    raw = gateway.complete(
                        body,
                        source.id,
                        prompt_version=corpus.config["prompt_version"],
                    )
                    request_finished = True
                except ValueError as exc:
                    request_finished = True
                    if gateway.stopped or str(exc).startswith(
                        ("gateway_", "research_stopped")
                    ):
                        stop = str(exc)
                finally:
                    # A post-request balance failure must not discard a paid response.
                    row = gateway.last_attempt(source.id)
                    if row:
                        calls += 1
                        corpus.save(
                            source,
                            raw=row.get("response", raw),
                            telemetry=row,
                            error=row.get("status")
                            if not row.get("response")
                            else None,
                            reason=reason,
                        )
                    elif request_finished:
                        reservation.unlink()
                if stop or gateway.stopped:
                    stop = stop or "gateway_balance_exhausted"
                    break
            else:
                continue
            corpus.view(news, state="running", cache_hits=hits, new_inference=calls)
        return corpus.view(
            news,
            state="stopped"
            if stop
            else "complete"
            if all(corpus.get(n) for n in news)
            else "partial",
            cache_hits=hits,
            new_inference=calls,
            stop=stop,
        )


class Gateway:
    """Reuse the shared durable ledger and existing balance guard, without retries."""

    def __enter__(self):
        from ml.business_analysis_v1.live_smoke import Live, api_key, smoke_client
        from ml.business_analysis_v1.research_ledger import Ledger
        from ml.workflow_inspector_v1.inspector import load_key

        load_key()
        self.lock = ROOT / "ml/.scratch/ml-quality-research/visual-pipeline.guard"
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        self.guard = writer_lock(self.lock)
        self.guard.__enter__()
        self.client = smoke_client()
        self.output = self.lock.parent / f"ml041-{uuid.uuid4().hex}"
        self.output.mkdir()
        try:
            self.live = Live(
                self.client,
                api_key(),
                Ledger(self.lock.parent / "ledger.sqlite3"),
                self.output,
            )
            if self.live.balance() <= 70 or self.live.reset_at is None:
                raise ValueError("gateway_balance_unavailable_or_exhausted")
            response = self.client.get(
                "https://changellenge.up.railway.app/v1/models",
                headers=self.live.headers,
            )
            response.raise_for_status()
            self.models = {m["id"] for m in response.json()["data"]}
            allowed = self.live.allowed_models
            self.models.intersection_update(
                allowed if isinstance(allowed, list) else []
            )
            if not self.models:
                raise ValueError("gateway_model_permissions_unavailable")
        except BaseException:
            self.client.close()
            self.guard.__exit__(None, None, None)
            raise
        return self

    @property
    def stopped(self):
        return self.live.stopped

    def complete(self, *args, **kwargs):
        self.case_id = args[1]
        self.before = set(self.output.glob("attempt-*.json"))
        if args[0]["model"] not in self.models:
            self.live.stopped = True
            raise ValueError("gateway_model_unavailable")
        return self.live.complete(*args, **kwargs)

    def last_attempt(self, case_id):
        paths = set(self.output.glob("attempt-*.json")) - self.before
        if not paths:
            return None
        path = next(iter(paths))
        row = json.loads(path.read_text(encoding="utf-8"))
        if row["case_id"] != case_id:
            raise ValueError("attempt source mismatch")
        row["path"] = str(path.relative_to(ROOT))
        return row

    def __exit__(self, *_):
        self.client.close()
        self.guard.__exit__(None, None, None)
