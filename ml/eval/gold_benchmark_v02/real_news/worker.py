import fcntl
import hashlib
import json
import os
import signal
import time
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import ValidationError

from ml.night_event_corpus.contracts import News
from ml.night_event_corpus.pipeline import run_pipeline
from ml.semantic_feed_v1.semantic import MODEL, fingerprint

ROOT = Path("/run-data")
INPUTS = Path("/inputs")
stopping = False


def stop(signum, frame):
    global stopping
    stopping = True


def now():
    return datetime.now(UTC).isoformat()


def read(path):
    return json.loads(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        json.dump(value, file, ensure_ascii=False, separators=(",", ":"))
        file.write("\n")
        file.flush()
        os.fsync(file.fileno())
    tmp.replace(path)


class DispatchError(ValueError):
    pass


class Gateway:
    def __init__(self):
        settings = dict(
            line.strip().split("=", 1)
            for line in Path("/gateway.env").read_text().splitlines()
            if line.strip() and not line.startswith("#")
        )
        base = settings["LLM_BASE_URL"].strip().rstrip("/")
        parsed = urlsplit(base)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("invalid_gateway_url")
        self.base = base
        self.client = httpx.Client(
            headers={"Authorization": "Bearer " + settings["LLM_API_KEY"].strip()},
            follow_redirects=False,
            timeout=httpx.Timeout(150, connect=12),
        )
        self.stats = Counter()
        self.by_model = {}
        self.failures = 0
        self.progress = None
        self.root = ROOT / "requests"
        self.root.mkdir(exist_ok=True)
        for saved in self.root.glob("*/*.receipt.json"):
            self.record(read(saved))

    def record(self, receipt):
        self.stats["responses_recorded"] += 1
        self.stats["successful_http"] += int(receipt.get("http_status") == 200)
        self.stats["gateway_errors"] += int(receipt["outcome"] != "ok")
        model = self.by_model.setdefault(receipt["model"], Counter())
        model["responses"] += 1
        model["latency_ms"] += receipt["latency_ms"]
        usage = receipt.get("usage")
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            if isinstance(usage, dict) and type(usage.get(field)) is int:
                self.stats[field] += usage[field]
                model[field] += usage[field]

    def submit(self, stage, scope, request):
        if stopping or self.failures >= 3:
            raise InterruptedError("halted before further dispatch")
        body = dict(request)
        model = body["model"]
        if model == MODEL:
            body.update(reasoning_effort="low", max_tokens=20000)
        elif body.get("reasoning_effort") is not None:
            raise ValueError("unsupported_reasoning_config")
        key = fingerprint([stage, scope, body])
        folder = self.root / key[:2]
        for attempt in range(3):
            prefix = folder / f"{key}-{attempt + 1}"
            reserved = prefix.with_suffix(".reservation.json")
            receipt_path = prefix.with_suffix(".receipt.json")
            if receipt_path.exists():
                receipt = read(receipt_path)
            elif reserved.exists():
                raise InterruptedError("previous_dispatch_uncertain")
            else:
                if stopping:
                    raise InterruptedError("stop requested")
                write(
                    reserved,
                    {
                        "stage": stage,
                        "scope": scope,
                        "request_fingerprint": key,
                        "model": model,
                        "reasoning_effort": body.get("reasoning_effort"),
                        "max_tokens": body.get("max_tokens"),
                        "at": now(),
                    },
                )
                if self.progress:
                    self.progress("requesting", stage=stage, model=model)
                tick = time.monotonic()
                receipt = {"model": model, "stage": stage}
                try:
                    response = self.client.post(
                        self.base + "/chat/completions", json=body
                    )
                    receipt["http_status"] = response.status_code
                    if response.status_code == 200:
                        data = response.json()
                        choice = data["choices"][0]
                        receipt.update(
                            content=choice["message"].get("content"),
                            finish_reason=choice.get("finish_reason"),
                            usage=data.get("usage"),
                            outcome="ok",
                        )
                    else:
                        receipt["outcome"] = "http_error"
                except (
                    httpx.HTTPError,
                    ValueError,
                    KeyError,
                    TypeError,
                    IndexError,
                ) as exc:
                    receipt.update(outcome="technical_error", error=type(exc).__name__)
                receipt.update(
                    latency_ms=round((time.monotonic() - tick) * 1000), at=now()
                )
                write(receipt_path, receipt)
                self.record(receipt)
            if receipt["outcome"] == "ok":
                self.failures = 0
                if receipt["finish_reason"] not in (None, "stop") or not isinstance(
                    receipt["content"], str
                ):
                    raise DispatchError("incomplete_model_response")
                return receipt["content"]
            http_status = receipt.get("http_status")
            backoff = (
                15 * (attempt + 1)
                if http_status in {409, 429} and attempt < 2
                else 5
                if http_status in {500, 502, 503, 504} and attempt == 0
                else 0
            )
            if backoff:
                if (
                    not stopping
                    and not receipt_path.with_name(
                        f"{key}-{attempt + 2}.receipt.json"
                    ).exists()
                ):
                    for _ in range(backoff):
                        if stopping:
                            raise InterruptedError("stop requested")
                        time.sleep(1)
                continue
            self.failures += 1
            raise DispatchError(
                "gateway_" + str(receipt.get("http_status") or receipt["outcome"])
            )


class Run:
    def __init__(self):
        self.gateway = Gateway()
        self.gateway.progress = self.request_state
        self.news = {
            row["id"]: News.model_validate(row) for row in rows(INPUTS / "news.jsonl")
        }
        self.versions = {
            row["news_id"]: row for row in rows(INPUTS / "news_versions.jsonl")
        }
        self.profile_rows = rows(INPUTS / "company_profiles.jsonl")
        self.phase = "starting"
        self.summary = {}
        self.started_at = now()
        manifest = read(ROOT / "manifest.json")
        self.as_of = date.fromisoformat(manifest["as_of"])
        for name, expected in manifest["files"].items():
            if hashlib.sha256((INPUTS / name).read_bytes()).hexdigest() != expected:
                raise ValueError(f"input_hash_mismatch:{name}")
        if (
            set(self.news) != set(self.versions)
            or len(self.news) != manifest["articles"]
            or len(self.profile_rows) != manifest["profiles"]
        ):
            raise ValueError("input_manifest_count_mismatch")
        self.summary.update(commit=manifest["commit"], as_of=manifest["as_of"])

    def request_state(self, status, **request):
        self.progress(status, active_request=request)

    def progress(self, status="running", **extra):
        write(
            ROOT / "progress.json",
            {
                "status": status,
                "phase": self.phase,
                "started_at": self.started_at,
                "updated_at": now(),
                "articles_total": len(self.news),
                "companies": len(self.profile_rows),
                **self.summary,
                **extra,
                "gateway": self.gateway.stats,
                "by_model": self.gateway.by_model,
            },
        )

    def checkpoint(self):
        if stopping:
            raise InterruptedError("stop requested")
        if self.gateway.failures >= 3:
            raise InterruptedError("three consecutive gateway failures")

    def extract(self):
        self.phase = "event_corpus"
        counts = Counter()
        by_medium = {
            kind: {
                "total": sum(
                    v["source_quality"] == kind for v in self.versions.values()
                ),
                "articles_done": 0,
                "events": 0,
                "statuses": Counter(),
            }
            for kind in ("archive_exact", "source_verified_summary")
        }
        stats = {
            "articles_done": 0,
            "events_extracted": 0,
            "extraction_status": counts,
            "by_medium": by_medium,
        }
        self.summary.update(stats)
        for news_id, news in self.news.items():
            self.checkpoint()
            provenance = self.versions[news_id]
            version = provenance["news_version_id"]
            medium = provenance["source_quality"]
            assert (
                fingerprint(news.model_dump()) == self.versions[news_id]["fingerprint"]
            )
            path = ROOT / "extractions" / f"{version:04}.json"
            if path.exists():
                data = read(path)
            else:

                def infer(spec, news_id=news_id):
                    request = {
                        "model": spec["model"],
                        "temperature": 0,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": spec["system"]},
                            {
                                "role": "user",
                                "content": json.dumps(
                                    {"schema": spec["schema"], "source": spec["input"]},
                                    ensure_ascii=False,
                                ),
                            },
                        ],
                        "response_format": {"type": "json_object"},
                    }
                    content = self.gateway.submit(
                        "corpus_" + spec["stage"], news_id, request
                    )
                    return json.loads(content)

                try:
                    data = run_pipeline(
                        news,
                        version,
                        infer,
                        MODEL,
                        MODEL,
                        stopping=lambda: stopping,
                        reference_summary=medium == "source_verified_summary",
                    )
                except (DispatchError, ValidationError, ValueError) as exc:
                    data = {
                        "status": "failed",
                        "error": (
                            str(exc)
                            if isinstance(exc, DispatchError)
                            else type(exc).__name__
                        ),
                        "events": [],
                    }
                    if isinstance(exc, ValidationError):
                        data["validation_errors"] = [
                            {"location": list(error["loc"]), "type": error["type"]}
                            for error in exc.errors(
                                include_input=False, include_url=False
                            )
                        ]
                data.update(
                    news_id=news_id,
                    version=version,
                    source_quality=medium,
                    benchmark_article_id=provenance["benchmark_article_id"],
                )
                write(path, data)
            self.summary["articles_done"] += 1
            self.summary["events_extracted"] += len(data["events"])
            counts[data["status"]] += 1
            by_medium[medium]["articles_done"] += 1
            by_medium[medium]["events"] += len(data["events"])
            by_medium[medium]["statuses"][data["status"]] += 1
            self.progress()
        self.checkpoint()


def main():
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with (ROOT / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run = Run()
        try:
            run.progress()
            run.extract()
            run.phase = "downstream_setup"
            from .downstream import process

            process(run)
        except InterruptedError as exc:
            run.progress("paused", pause_reason=str(exc))
            return
        except Exception as exc:
            run.progress("failed", error=type(exc).__name__)
            raise
        run.phase = "completed"
        run.progress("completed")


if __name__ == "__main__":
    main()
