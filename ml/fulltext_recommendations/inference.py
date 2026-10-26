"""Exact request cache; reserve before dispatch, never retry uncertain paid work."""

import json
import os
import sqlite3
import sys
from pathlib import Path

import httpx

from ml.business_analysis_v1.live_smoke import api_key
from ml.event_corpus_v1.locking import writer_lock
from ml.semantic_feed_v1.runner import ControlledRunner
from ml.semantic_feed_v1.semantic import fingerprint, write_new

ROOT = Path(__file__).resolve().parents[1]
# Writable runtime state (request cache, ledger, worker traces). In Docker it is a
# named volume (ML_STATE_DIR); locally it defaults to the ignored ml/.scratch.
STATE = Path(os.environ.get("ML_STATE_DIR") or ROOT / ".scratch")
STORAGE = STATE / "ml06"
LEDGER = STATE / "ml-quality-research/ledger.sqlite3"


class Inference:
    def __init__(self, context, *, live=False, storage=STORAGE):
        self.context, self.live, self.storage = context, live, Path(storage)
        self.runner = self.client = None
        self.receipts = []

    def check(self):
        if self.context.cancelled.is_set() or self.context.remaining_seconds <= 1:
            raise ValueError("deadline_or_cancellation")

    def complete(self, body):
        self.check()
        key = fingerprint(body)
        cache = self.storage / "cache" / (key + ".json")
        cache.parent.mkdir(parents=True, exist_ok=True)
        with writer_lock(cache.with_suffix(".guard")):
            if cache.exists():
                saved = json.loads(cache.read_text(encoding="utf-8"))
                if saved["request"] != body or saved["response_hash"] != fingerprint(
                    saved["response"]
                ):
                    raise ValueError("cache_integrity_error")
                self.receipts.append(
                    {
                        "request_fingerprint": key,
                        "cache_hit": True,
                        "response_hash": saved["response_hash"],
                        "ledger_case_id": key,
                    }
                )
                return saved["response"]
            if not self.live:
                raise ValueError("offline_cache_miss")
            attempted = self.storage / "attempted" / (key + ".json")
            if attempted.exists():
                # Budget refusal before reservation is resumable; paid/uncertain rows are not.
                # A gateway error status (http_error) was answered without generation.
                try:
                    with sqlite3.connect(LEDGER.as_uri() + "?mode=ro", uri=True) as db:
                        paid = db.execute(
                            "SELECT 1 FROM attempts WHERE case_id=? AND status<>'http_error' LIMIT 1",
                            (key,),
                        ).fetchone()
                except sqlite3.Error:
                    paid = True
                if paid:
                    raise ValueError("paid_attempt_requires_reconciliation")
            if self.runner is None:
                self.client = httpx.Client(timeout=30, follow_redirects=False)
                self.runner = ControlledRunner(
                    client=self.client,
                    key=api_key(),
                    ledger=LEDGER,
                    output=self.storage / "dispatch",
                    live=True,
                    max_attempts=sys.maxsize,
                    sequential_pilot=True,
                )
                self.runner.preflight(contract_probe=True, reasoning_effort="high")
                self.runner.supported_reasoning = ("high",)
            self.check()
            self.client.timeout = httpx.Timeout(
                min(180, self.context.remaining_seconds - 0.5),
                connect=min(15, self.context.remaining_seconds - 0.5),
            )
            # Persist before dispatch: a crash can never trigger a hidden paid retry.
            if not attempted.exists():
                write_new(attempted, {"request_fingerprint": key, "request": body})
            raw = self.runner.complete(body, key)
            write_new(
                cache,
                {"request": body, "response": raw, "response_hash": fingerprint(raw)},
            )
            self.receipts.append(
                {
                    "request_fingerprint": key,
                    "cache_hit": False,
                    "response_hash": fingerprint(raw),
                    "ledger_case_id": key,
                }
            )
            self.check()
            return raw

    def close(self):
        if self.client is not None:
            self.client.close()
