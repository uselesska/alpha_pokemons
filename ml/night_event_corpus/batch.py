"""Freeze a nightly input batch and run matching after extraction closes it."""

import os
import re
from pathlib import Path

from .database import target_database
from .event_matching.__main__ import read_json, snapshot, write_json
from .event_matching.matching import fingerprint, make_report, validated_report

OPEN_STATUSES = {"missing", "pending", "running", "retryable_failure"}


def selected_inputs(store, selection_path):
    selection = read_json(selection_path)
    ids = selection["news_version_ids"]
    if (
        selection["database"] != target_database()
        or not isinstance(ids, list)
        or not ids
        or any(type(value) is not int or value < 1 for value in ids)
        or ids != sorted(set(ids))
    ):
        raise ValueError("invalid_batch_selection")
    rows = store.selected_publications(ids)
    if (
        [row["id"] for row in rows] != ids
        or len({row["source_news_id"] for row in rows}) != len(ids)
        or rows != selection["inputs"]
    ):
        raise ValueError("batch_inputs_changed")
    return ids


class Batch:
    def __init__(self, store, pipeline, batch_id, root, age_days):
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", batch_id):
            raise ValueError("invalid_batch_id")
        if age_days < 1:
            raise ValueError("invalid_backfill_window")
        self.store = store
        self.pipeline = pipeline
        self.batch_id = batch_id
        self.path = Path(root) / batch_id
        self.path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.report_path = self.path / "report.json"
        self.production = target_database() == "radar"
        selected = (
            selected_inputs(store, os.environ["NIGHT_INPUT_SELECTION_FILE"])
            if self.production
            else None
        )
        manifest = self.path / "manifest.json"
        if manifest.exists():
            saved = read_json(manifest)
            if saved["pipeline"] != pipeline:
                raise ValueError("batch_pipeline_changed")
            self.ids = saved["news_version_ids"]
            if selected is not None and self.ids != selected:
                raise ValueError("batch_inputs_changed")
        elif selected is not None:
            self.ids = selected
            write_json(manifest, {"pipeline": pipeline, "news_version_ids": self.ids})
        else:
            processed = set()
            for report in self.path.parent.glob("*/report.json"):
                previous = read_json(report.parent / "manifest.json")
                if previous["pipeline"] == pipeline:
                    processed.update(previous["news_version_ids"])
            self.ids = store.freeze_batch(pipeline, age_days, sorted(processed))
            write_json(manifest, {"pipeline": pipeline, "news_version_ids": self.ids})
        if self.production:
            self.store.register_batch(batch_id, pipeline, self.ids)
        self.store.enqueue_batch(pipeline, self.ids)

    def state(self):
        counts = self.store.batch_status(self.pipeline, self.ids)
        pending = sum(counts.get(status, 0) for status in OPEN_STATUSES)
        return {
            "batch_id": self.batch_id,
            "input_versions": len(self.ids),
            "unfinished": pending,
            "statuses": counts,
        }

    def report(self, *, gateway_key, emit, stopping):
        state = self.state()
        if state["unfinished"] or stopping():
            emit("batch_partial", **state)
            return
        if self.report_path.exists():
            self.publish(validated_report(read_json(self.report_path)))
            emit("batch_report_reused", **state)
            return

        frozen = self.path / "snapshot.json"
        if not frozen.exists():
            write_json(frozen, snapshot(self.store.db))
        observations = read_json(frozen)
        batch_sources = set(self.ids)
        current_events = {
            event["event_id"]
            for event in observations
            if any(s["news_version_id"] in batch_sources for s in event["sources"])
        }
        emit("batch_matching_started", **state)
        if os.environ.get("NIGHT_MATCH_LIVE", "0") == "1":
            from .event_matching.ledger import ReviewLedger
            from .event_matching.review import HTTPSGateway, review_pair

            max_attempts = int(os.environ["NIGHT_MATCH_MAX_ATTEMPTS"])
            unpriced = os.environ.get("NIGHT_MATCH_NO_BUDGET_CAP", "0") == "1"
            budget = None if unpriced else os.environ["NIGHT_MATCH_BUDGET"]
            prices = (
                None if unpriced else read_json(os.environ["NIGHT_MATCH_PRICES_FILE"])
            )
            with HTTPSGateway(os.environ["NIGHT_LLM_BASE_URL"], gateway_key) as gateway:
                ledger = ReviewLedger(
                    self.path / "attempts.sqlite3",
                    gateway,
                    max_attempts=max_attempts,
                    budget=budget,
                    prices=prices,
                )
                try:

                    def review(left, right, reason):
                        if stopping():
                            raise InterruptedError("matching_stopped")
                        ledger_status = review_pair(
                            left, right, ledger, escalate_reason=reason
                        )
                        emit(
                            "batch_pair_reviewed",
                            batch_id=self.batch_id,
                            stages=[
                                step["stage"] for step in ledger_status["attempts"]
                            ],
                            outcome=ledger_status.get(
                                "technical_error", ledger_status["decision"]
                            ),
                        )
                        return ledger_status

                    result = make_report(
                        observations, review=review, focus=current_events
                    )
                    result["review_ledger"] = ledger.summary()
                finally:
                    ledger.close()
        else:
            result = make_report(observations, focus=current_events)
        if stopping():
            raise InterruptedError("matching_stopped")
        incomplete = any(
            decision.get("technical_error") in {"attempt_limit", "budget_limit"}
            for decision in result["decisions"]
        )
        result["batch"] = {**state, "matching_complete": not incomplete}
        if incomplete:
            for group in result["groups"]:
                group["eligible_for_apply"] = False
        result.pop("report_id")
        result["report_id"] = fingerprint(result)
        if incomplete:
            write_json(self.path / "partial-report.json", result)
            self.publish(result)
            emit("batch_matching_partial", **state, counts=result["counts"])
            return
        write_json(self.report_path, result)
        self.publish(result)
        emit(
            "batch_matching_complete",
            **state,
            counts=result["counts"],
            groups=len(result["groups"]),
        )

    def publish(self, report):
        if self.production:
            summary = {
                key: report[key] for key in ("report_id", "batch", "counts", "groups")
            }
            summary["llm_pairs"] = sum(
                decision["method"] == "model" for decision in report["decisions"]
            )
            summary["groups"] = [
                {key: value for key, value in group.items() if key != "decisions"}
                for group in summary["groups"]
            ]
            self.store.publish_batch_report(self.batch_id, summary)
