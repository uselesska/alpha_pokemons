"""NE-05 sequential experiment only; production extractor limits are unchanged."""

import hashlib
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

import httpx

from .. import extractor as model
from ..contracts import NewsSnapshot
from ..pipeline import write_json

ROOT = Path("ml/.scratch/ne05")
PHASES = {
    "before": [0, 3, 6, 13, 23, 19],
    "after": [0, 3, 6, 13, 23, 19],
    "other": [1, 2, 4, 5, 7, 8, 9, 10],
    "control": list(range(25, 35)),
}


class AttemptBudget:
    def __init__(self, path: Path):
        self.path = path

    def used(self):
        if not self.path.exists():
            return 0
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            count = data["attempts"]
            if (
                type(count) is not int
                or not 0 <= count <= 30
                or data.get("limit") != 30
            ):
                raise ValueError
            return count
        except (ValueError, TypeError, KeyError):
            raise ValueError("invalid_budget") from None

    def reserve(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock = self.path.with_suffix(".lock")
        handle = lock.open("x")
        try:
            with handle:
                count = self.used()
                if count >= 30:
                    raise ValueError("budget_exhausted")
                write_json(self.path, {"limit": 30, "attempts": count + 1})
        finally:
            lock.unlink()


def load_key():
    key = os.environ.get("NEWS_EVENTS_API_KEY", "")
    if not key:
        for line in Path(".env").read_text(encoding="utf-8-sig").splitlines():
            match = re.match(
                r"\s*(?:export\s+)?NEWS_EVENTS_API_KEY\s*=\s*(.*?)\s*$", line
            )
            if match:
                key = match[1]
                if key[:1] in ('"', "'") and key[-1:] == key[:1]:
                    key = key[1:-1]
                else:
                    key = key.split(" #", 1)[0].strip()
    if not key:
        raise ValueError("missing_api_key")
    return key


def run(phase: str, prompt_path: Path):
    logging.disable(logging.CRITICAL)
    ROOT.mkdir(parents=True, exist_ok=True)
    prompt = prompt_path.read_text(encoding="utf-8")
    digest = hashlib.sha256(prompt.encode()).hexdigest()
    manifest_path = ROOT / "manifest.json"
    labels_path = Path("ml/news_events_v1/eval/labels.json")
    labels_hash = hashlib.sha256(labels_path.read_bytes()).hexdigest()
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest["labels_sha256"] != labels_hash or manifest["phases"] != PHASES:
            raise ValueError("experiment_inputs_changed")
    else:
        manifest = {"phases": PHASES, "labels_sha256": labels_hash, "prompts": {}}
    if phase in manifest["prompts"] and manifest["prompts"][phase] != digest:
        raise ValueError("phase_prompt_changed")
    if phase != "before":
        previous = list(PHASES)[list(PHASES).index(phase) - 1]
        if not (ROOT / f"{previous}-analysis.md").exists():
            raise ValueError("previous_phase_analysis_required")
        if any(not (ROOT / f"{previous}-{i}.json").exists() for i in PHASES[previous]):
            raise ValueError("previous_phase_incomplete")
    if phase == "control":
        frozen = json.loads((ROOT / "frozen-prompt.json").read_text())
        if frozen["sha256"] != digest:
            raise ValueError("control_prompt_not_frozen")
    manifest["prompts"][phase] = digest
    write_json(manifest_path, manifest)
    model.PROMPT = prompt
    model.PROMPT_VERSION = "ne05/" + prompt_path.stem
    key = load_key()
    os.environ["NEWS_EVENTS_API_KEY"] = key
    # Select input news only. Reference labels are never included in requests.
    examples = json.loads(labels_path.read_text(encoding="utf-8"))["examples"]
    budget = AttemptBudget(ROOT / "attempts.json")
    for index in PHASES[phase]:
        result_path = ROOT / f"{phase}-{index}.json"
        if result_path.exists():
            continue
        if (ROOT / "STOP").exists():
            raise ValueError("stopped")
        news = NewsSnapshot.model_validate(examples[index]["news"])
        assert examples[index]["split"] == (
            "control" if phase == "control" else "development"
        )
        record = {
            "phase": phase,
            "index": index,
            "news_id": news.id,
            "title": news.title,
            "prompt_sha256": digest,
            "prompt_version": model.PROMPT_VERSION,
            "responses": [],
        }

        def before(request):
            if (ROOT / "STOP").exists():
                raise ValueError("stopped")
            budget.reserve()

        def after(response, record=record):
            if response.status_code in (402, 429):
                (ROOT / "STOP").touch()
            response.read()
            item = {
                "http_status": response.status_code,
                "gateway": str(response.request.url).rsplit("/chat/completions", 1)[0],
            }
            try:
                data = response.json()
                usage = data.get("usage") or {}
                item["usage"] = {
                    k: v
                    for k, v in usage.items()
                    if k in ("prompt_tokens", "completion_tokens", "total_tokens")
                    and type(v) is int
                }
                if response.status_code == 200:
                    item["content"] = str(
                        data["choices"][0]["message"]["content"]
                    ).replace(key, "[REDACTED]")
                else:
                    error = str(data.get("error", {})).lower()
                    if response.status_code in (402, 429) or any(
                        s in error
                        for s in (
                            "quota",
                            "budget",
                            "insufficient",
                            "credit",
                            "balance",
                        )
                    ):
                        (ROOT / "STOP").touch()
                    item["error_flags"] = [
                        s
                        for s in ("quota", "budget", "schema", "auth", "unsupported")
                        if s in error
                    ]
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                item["body_format"] = "unexpected"
            record["responses"].append(item)

        start = time.monotonic()
        with httpx.Client(
            timeout=30,
            follow_redirects=False,
            event_hooks={"request": [before], "response": [after]},
        ) as http:
            extractor = model.Extractor(
                ROOT / f"cases/{phase}-{index}",
                run_id="single",
                max_attempts=1,
                live=True,
                http=http,
            )
            try:
                event = extractor.process(news)
                record.update(status="VALIDATED", event=event.model_dump(mode="json"))
            except model.ProcessingError as error:
                record.update(
                    status="REJECTED", error=str(error), error_reason=error.reason
                )
            except (ValueError, OSError, httpx.HTTPError, TypeError, KeyError):
                record.update(status="ERROR", error="local_or_transport_error")
        record["latency_ms"] = (time.monotonic() - start) * 1000
        record["physical_attempts_total"] = budget.used()
        write_json(result_path, record)
        print(
            json.dumps(
                {
                    "phase": phase,
                    "index": index,
                    "status": record["status"],
                    "attempts": budget.used(),
                }
            ),
            flush=True,
        )
        if (
            record["status"] == "ERROR"
            or not record["responses"]
            or record["responses"][0]["http_status"] != 200
        ):
            raise ValueError("stop_and_diagnose")


if __name__ == "__main__":
    try:
        handle = (ROOT.parent / "ne05-running.lock").open("x")
        try:
            with handle:
                run(sys.argv[1], Path(sys.argv[2]))
        finally:
            (ROOT.parent / "ne05-running.lock").unlink()
    except (ValueError, OSError, httpx.HTTPError, TypeError, KeyError):
        raise SystemExit(
            "experiment stopped; inspect sanitized local evidence"
        ) from None
