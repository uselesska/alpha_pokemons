"""Inspector orchestration over saved Events; extraction is never repeated."""

import json
import re
import threading
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from ml.company_event_matching_v1.matching import checked, rank
from ml.event_corpus_v1.report import open_corpus
from ml.news_events_v1.contracts import NewsEvent
from ml.news_events_v1.pipeline import write_json

from .discovery import discover
from .semantic import MODEL, review, validate_result

STORAGE = Path(__file__).resolve().parents[1] / ".scratch/semantic-feed"


def feed_cards(run):
    """Keep research and refusals separate; never collapse distinct events."""
    cards = []
    for pair in run["pairs"]:
        trace = run["reviews"].get(pair["pair_id"])
        result = (
            (trace.get("ai_review", {}).get("reviewed_result") or trace.get("result"))
            if trace
            else None
        )
        if not result or result["decision"] not in ("direct", "supported_conditional"):
            continue
        news = run["news"][pair["news_id"]]
        cards.append(
            {
                "news": news,
                "company_id": pair["company_id"],
                "event_type": pair["event_type"],
                "event_modality": result["event_modality"],
                "decision": result["decision"],
                "matcher_version": "semantic/1",
                "text": (
                    "Возможно при выполнении условий: "
                    if result["decision"] == "supported_conditional"
                    else ""
                )
                + result["economic_bridge"],
                "realization_conditions": result["realization_conditions"],
                "missing_evidence": result["missing_evidence"],
                "company_feature_refs": result["company_feature_refs"],
                "event_evidence_refs": result["event_evidence_refs"],
                "reviewer_status": result["reviewer_status"],
                "decision_origin": "ai_assisted_adjudication"
                if trace.get("ai_review")
                else "model_after_deterministic_checks",
                "trace_pair_id": pair["pair_id"],
                "related_topic": pair["event_type"],
                "grouping": "related topic only; original publications remain separate",
            }
        )
    return cards


class SemanticService:
    def __init__(self, pipeline, storage=STORAGE):
        self.pipeline, self.storage = pipeline, Path(storage)
        self.storage_lock = threading.RLock()
        self.storage.mkdir(parents=True, exist_ok=True)

    def save(self, run):
        with self.storage_lock:
            write_json(self.storage / "runs" / (run["run_id"] + ".json"), run)

    def load(self, run_id):
        if not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{32}", run_id):
            raise ValueError("invalid semantic run ID")
        with self.storage_lock:
            return json.loads(
                (self.storage / "runs" / (run_id + ".json")).read_text(encoding="utf-8")
            )

    def history(self):
        rows = [
            {
                k: r[k]
                for k in (
                    "run_id",
                    "company_id",
                    "corpus",
                    "created_at",
                    "state",
                    "progress",
                )
            }
            for p in sorted((self.storage / "runs").glob("*.json"), reverse=True)
            for r in [self.load(p.stem)]
        ]
        return sorted(rows, key=lambda r: r["created_at"], reverse=True)

    def discovery(self, name, company_id):
        corpus = open_corpus(name)
        profile = self.pipeline.profiles[company_id]
        news = self.pipeline.source.by_id
        # Reading exact immutable cache keys validates snapshot/config identity.
        records = [corpus.get(n) for n in self.pipeline.source.news]
        events = [
            NewsEvent.model_validate(e) for r in records if r for e in r["events"]
        ]
        for event in events:
            checked(event, news[event.news_id])
        pairs = discover(profile, events, news)
        run = {
            "run_id": uuid.uuid4().hex,
            "created_at": datetime.now(UTC).isoformat(),
            "corpus": name,
            "company_id": company_id,
            "state": "complete",
            "source_fingerprint": self.pipeline.dataset,
            "pairs": pairs,
            "events": {e.news_id: e.model_dump() for e in events},
            "news": {e.news_id: news[e.news_id].model_dump() for e in events},
            "comparison": {
                version: rank(profile, events, news, version=version)
                for version in ("baseline", "economic/2")
            },
            "reviews": {},
            "feed": [],
            "errors": [],
            "usage": {
                "attempts": 0,
                "total_tokens": 0,
                "latency_seconds": 0,
                "actual_cost": None,
            },
            "progress": {"total": 0, "completed": 0, "cache_hits": 0},
            "coverage": {
                "saved_records": sum(r is not None for r in records),
                "events": len(events),
                "considered_pairs": len(events),
                "discovered_pairs": len(pairs),
                "new_extraction": 0,
            },
            "settings": {
                "model": MODEL,
                "reasoning_effort": "high",
                "max_tokens": None,
            },
        }
        self.save(run)
        return run

    def prepare(self, run_id, pair_ids):
        run = self.load(run_id)
        if run["source_fingerprint"] != self.pipeline.dataset:
            raise ValueError("source/profile identity changed; rediscover")
        known = {p["pair_id"] for p in run["pairs"]}
        if (
            not isinstance(pair_ids, list)
            or not 1 <= len(pair_ids) <= 30
            or any(not isinstance(p, str) for p in pair_ids)
            or len(set(pair_ids)) != len(pair_ids)
            or not set(pair_ids) <= known
        ):
            raise ValueError("select 1..30 distinct discovered pairs")
        run["state"] = "running"
        run["progress"] = {"total": len(pair_ids), "completed": 0, "cache_hits": 0}
        self.save(run)
        return run

    def process(self, run, pair_ids, *, live=False, complete=None):
        phase = "review"
        try:
            for pair in run["pairs"]:
                if pair["pair_id"] not in pair_ids:
                    continue
                phase = "review"
                trace = review(
                    self.pipeline.profiles[run["company_id"]],
                    NewsEvent.model_validate(run["events"][pair["news_id"]]),
                    self.pipeline.source.by_id[pair["news_id"]],
                    pair,
                    storage=self.storage,
                    live=live,
                    complete=complete,
                    **run["settings"],
                )
                adjudications = (
                    Path(__file__).with_name("reports")
                    / "continuation/adjudications.json"
                )
                if adjudications.exists():
                    overlays = json.loads(adjudications.read_text(encoding="utf-8"))[
                        "reviews"
                    ]
                    overlay = next(
                        (o for o in overlays if o["cache_key"] == trace["cache_key"]),
                        None,
                    )
                    if overlay and overlay.get("reviewed_result"):
                        validate_result(
                            json.dumps(overlay["reviewed_result"]), trace["context"]
                        )
                        trace = {**trace, "ai_review": overlay}
                run["reviews"][pair["pair_id"]] = trace
                run["progress"]["completed"] += 1
                run["progress"]["cache_hits"] += int(trace["cache_hit"])
                phase = "feed"
                run["feed"] = feed_cards(run)
                phase = "persist"
                self.save(run)
            run["state"] = "complete"
        except (ValueError, OSError) as exc:
            code = (
                str(exc)
                if str(exc)
                in {
                    "verified_gateway_pricing_unavailable",
                    "reasoning_setting_unverified",
                    "gateway_budget_margin_exhausted",
                    "unreconciled_gateway_attempts",
                    "semantic_dispatch_locked",
                    "another_writer_is_active",
                }
                else "verification_unavailable"
            )
            run["reviews"][pair["pair_id"]] = {
                "result": None,
                "error": "verification_unavailable",
                "failure_code": code,
                "cache_hit": False,
                "pair_id": pair["pair_id"],
                "failure_stage": phase,
                "failure_type": type(exc).__name__,
            }
            if phase == "review":
                run["progress"]["completed"] += 1
            run["state"] = "error"
            run["errors"].append(code)
        finally:
            run["guard_unavailable"] = sum(
                bool(r.get("error")) for r in run["reviews"].values()
            )
            run["decision_counts"] = dict(
                Counter(
                    (
                        r.get("ai_review", {}).get("reviewed_result")
                        or r.get("result")
                        or {}
                    ).get("decision", "verification_unavailable")
                    for r in run["reviews"].values()
                )
            )
            self.save(run)
        return run
