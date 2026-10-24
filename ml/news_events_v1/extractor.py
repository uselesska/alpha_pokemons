"""Sequential bounded extractor. Fake HTTP is the same seam used by live calls."""

import hashlib
import json
import os
import re
import time
from pathlib import Path

import httpx

from .contracts import Extraction, NewsEvent, NewsSnapshot, Processing
from .pipeline import assemble, write_json

MODEL = "google/gemma-4-26b-a4b-it"
PRIMARY = "https://changellenge.up.railway.app/v1"
SECONDARY = "https://api.alfahack-gateway26.ru/v1"
PROMPT_VERSION = "extract/2"
PROMPT = (Path(__file__).parent / "prompts/extract-v2.txt").read_text(encoding="utf-8")


def request(news: NewsSnapshot) -> dict:
    """The unchanged extract/2 request, shared with the loopback inspector."""
    news = NewsSnapshot.model_validate(news.model_dump())
    return {
        "model": MODEL,
        "temperature": 0,
        "max_tokens": 2000,
        "messages": [
            {"role": "system", "content": PROMPT},
            {
                "role": "user",
                "content": json.dumps(news.model_dump(), ensure_ascii=False),
            },
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "news_event",
                "strict": True,
                "schema": Extraction.model_json_schema(),
            },
        },
    }


class ProcessingError(Exception):
    """Allowlisted error code; never retain provider text or credential data."""

    def __init__(self, code: str, *, reason: str | None = None):
        super().__init__(code)
        self.reason = reason


class Extractor:
    # shortcut: sequential runner only; use backend coordination before concurrent workers.
    def __init__(
        self,
        storage: Path,
        *,
        run_id: str,
        max_attempts: int = 5,
        live: bool = False,
        http: httpx.Client | None = None,
    ):
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_id)
            or not 1 <= max_attempts <= 5
        ):
            raise ValueError("safe run_id and max_attempts between 1 and 5 required")
        if http is None and not live:
            raise ProcessingError("live_disabled")
        key = os.environ.get("NEWS_EVENTS_API_KEY") if live else None
        if live and not key:
            raise ProcessingError("missing_api_key")
        self.storage = storage
        self.storage.mkdir(parents=True, exist_ok=True)
        self.ledger = storage / f"run-{run_id}.json"
        self.limit = max_attempts
        self.http = (
            http
            if http is not None
            else httpx.Client(timeout=30, follow_redirects=False)
        )
        self.owns_http = http is None
        self.key = key

    def close(self):
        if self.owns_http:
            self.http.close()

    def _reserve(self):
        if (self.storage / "STOP").exists():
            raise ProcessingError("stopped")
        lock = self.ledger.with_suffix(".lock")
        try:
            handle = lock.open("x")
        except FileExistsError:
            raise ProcessingError("run_locked") from None
        try:
            with handle:
                try:
                    state = (
                        json.loads(self.ledger.read_text(encoding="utf-8"))
                        if self.ledger.exists()
                        else {"attempts": 0, "limit": self.limit}
                    )
                    if (
                        type(state["attempts"]) is not int
                        or state["attempts"] < 0
                        or state["limit"] != self.limit
                    ):
                        raise ValueError
                except (ValueError, KeyError, TypeError):
                    raise ProcessingError("invalid_ledger") from None
                if state["attempts"] >= self.limit:
                    raise ProcessingError("budget_exhausted")
                state["attempts"] += 1
                write_json(self.ledger, state)
        finally:
            lock.unlink()

    def process(self, news: NewsSnapshot) -> NewsEvent:
        # Revalidate even callers supplying a model_copy with unchecked updates.
        news = NewsSnapshot.model_validate(news.model_dump())
        body = request(news)

        def cache_path(gateway):
            digest = hashlib.sha256(
                json.dumps(
                    {
                        "request": body,
                        "gateway": gateway,
                        "prompt_version": PROMPT_VERSION,
                        "event_schema": NewsEvent.model_json_schema(),
                    },
                    sort_keys=True,
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            return self.storage / "cache" / f"{digest}.json"

        for gateway in (PRIMARY, SECONDARY):
            cache = cache_path(gateway)
            if not cache.exists():
                continue
            try:
                event = NewsEvent.model_validate_json(cache.read_text(encoding="utf-8"))
                checked = assemble(
                    news,
                    Extraction.model_validate(
                        event.model_dump(include=set(Extraction.model_fields))
                    ),
                    event.processing,
                )
                if (
                    event.model_dump(exclude={"processing"})
                    != checked.model_dump(exclude={"processing"})
                    or event.processing.model != MODEL
                    or event.processing.prompt_version != PROMPT_VERSION
                    or event.processing.gateway != gateway
                    or event.processing.date_guessed != news.date_guessed
                ):
                    raise ValueError
            except ValueError:
                raise ProcessingError("invalid_cache") from None
            event.processing.cache_hit = True
            return event
        started = time.monotonic()
        gateway = PRIMARY
        last_failure = None
        for attempt in range(2):
            try:
                self._reserve()
            except ProcessingError as error:
                if str(error) == "budget_exhausted" and last_failure:
                    raise ProcessingError(
                        last_failure, reason="retry_budget_exhausted"
                    ) from None
                raise
            try:
                response = self.http.post(
                    gateway + "/chat/completions",
                    json=body,
                    headers={"Authorization": f"Bearer {self.key}"} if self.key else {},
                    timeout=30,
                )
            except httpx.ConnectError:
                if attempt == 0:
                    last_failure = "connection_error"
                    gateway = SECONDARY
                    continue
                raise ProcessingError("connection_error") from None
            except httpx.TimeoutException:
                if attempt == 0:
                    last_failure = "timeout"
                    continue
                raise ProcessingError("timeout") from None
            except httpx.HTTPError:
                raise ProcessingError("transport_error") from None
            if (
                response.status_code == 429 or 500 <= response.status_code < 600
            ) and attempt == 0:
                last_failure = "provider_error"
                continue
            if response.status_code != 200:
                raise ProcessingError("provider_error") from None
            reason = "response_envelope"
            try:
                if len(response.content) > 200_000:
                    raise ValueError
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                reason = "json_syntax"
                json.loads(content)
                reason = "schema_validation"
                result = Extraction.model_validate_json(content)
                reason = "usage_validation"
                usage = data.get("usage")
                if usage is None:
                    usage = {}
                if not isinstance(usage, dict):
                    raise TypeError
                metadata = Processing(
                    model=MODEL,
                    gateway=gateway,
                    prompt_version=PROMPT_VERSION,
                    date_guessed=news.date_guessed,
                    attempts=attempt + 1,
                    prompt_tokens=usage.get("prompt_tokens"),
                    completion_tokens=usage.get("completion_tokens"),
                    latency_ms=(time.monotonic() - started) * 1000,
                )
                reason = "evidence_validation"
                try:
                    event = assemble(news, result, metadata)
                except ValueError as error:
                    reason = {
                        "inconsistent abstention": "inconsistent_abstention",
                        "supported facts and category required": "supported_facts_required",
                        "information gaps required": "information_gaps_required",
                        "summary must be extractive": "summary_not_extractive",
                        "quote absent from input": "quote_not_in_source",
                        "mention absent from quote": "mention_not_in_quote",
                        "numeric mention requires a digit": "invalid_numeric_mention",
                    }.get(str(error), "evidence_validation")
                    raise
            except (ValueError, KeyError, IndexError, TypeError):
                raise ProcessingError("invalid_response", reason=reason) from None
            write_json(cache_path(gateway), event.model_dump(mode="json"))
            # Persist allowlisted telemetry only; no raw provider data or headers.
            with (self.storage / "usage.jsonl").open("a", encoding="utf-8") as log:
                log.write(json.dumps(metadata.model_dump()) + "\n")
            return event
        raise ProcessingError("provider_error")
