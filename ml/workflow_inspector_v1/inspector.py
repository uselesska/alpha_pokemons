"""Local workflow inspection using the existing ML functions."""

import json
import os
from pathlib import Path

from pydantic import ValidationError

from ml.company_event_matching_v1.matching import load_profiles
from ml.news_events_v1.contracts import Extraction
from ml.news_events_v1.pipeline import (
    assemble,
    read_snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
STORAGE = ROOT / "ml/.scratch/workflow-inspector"


def load_key():
    if os.environ.get("NEWS_EVENTS_API_KEY"):
        return
    for path in (ROOT / "ml/.env", ROOT / ".env"):
        if path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                name, sep, value = line.partition("=")
                if (
                    sep
                    and name.strip().removeprefix("export ").strip()
                    == "NEWS_EVENTS_API_KEY"
                ):
                    value = value.strip()
                    if value[:1] in ('"', "'") and value[-1:] == value[:1]:
                        value = value[1:-1]
                    else:
                        value = value.split(" #", 1)[0].strip()
                    if value:
                        os.environ["NEWS_EVENTS_API_KEY"] = value
                        return


def clean(value):
    """Drop credential fields and redact the configured credential even in text."""
    if isinstance(value, dict):
        return {
            k: clean(v)
            for k, v in value.items()
            if not any(
                word in k.lower()
                for word in (
                    "authorization",
                    "api_key",
                    "secret",
                    "headers",
                    "credential",
                )
            )
        }
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, str):
        key = os.environ.get("NEWS_EVENTS_API_KEY")
        return value.replace(key, "[REDACTED]") if key else value
    return value


def validate_content(news, content, processing):
    checks = {"json": "SKIPPED", "pydantic": "SKIPPED", "evidence": "SKIPPED"}
    try:
        json.loads(content)
        checks["json"] = "PASS"
        result = Extraction.model_validate_json(content)
        checks["pydantic"] = "PASS"
        checks["insufficient_data"] = result.status == "insufficient_data"
        event = assemble(news, result, processing)
        checks["evidence"] = "PASS"
        return event, checks
    except (ValueError, TypeError) as error:
        stage = next(
            k for k in ("json", "pydantic", "evidence") if checks[k] == "SKIPPED"
        )
        checks[stage] = "FAILED"
        checks["error"] = (
            [{"path": list(e["loc"]), "type": e["type"]} for e in error.errors()]
            if isinstance(error, ValidationError)
            else str(error)
        )
        return None, checks


class Inspector:
    def __init__(self, storage=STORAGE):
        load_key()
        self.storage = storage
        self.news, _ = read_snapshot(ROOT / "data/news-snapshot/news.jsonl")
        self.by_id = {n.id: n for n in self.news}
        self.profiles = load_profiles(
            ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl"
        )
