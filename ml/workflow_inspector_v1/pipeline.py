"""Thin, local orchestration over the stable ML modules. No inference on load."""

import copy
import gzip
import hashlib
import json
import random
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from ml.business_analysis_v1.contracts import DraftV2, Role
from ml.business_analysis_v1.engine import (
    build_context,
    input_fingerprint,
    request,
    run,
)
from ml.business_analysis_v1.evidence import upgrade_context
from ml.business_analysis_v1.live_smoke import Live, api_key, smoke_client
from ml.business_analysis_v1.research_ledger import Ledger
from ml.company_event_matching_v1.matching import checked, rank
from ml.company_event_matching_v1.quality import decide
from ml.news_events_v1.contracts import NewsEvent, NewsSnapshot, Processing
from ml.news_events_v1.extractor import MODEL as EVENT_MODEL
from ml.news_events_v1.extractor import PROMPT_VERSION as EVENT_PROMPT
from ml.news_events_v1.extractor import request as event_request
from ml.news_events_v1.pipeline import baseline, write_json

from .inspector import ROOT, Inspector, clean, validate_content

MODEL = "z-ai/glm-5.3-flash"
STORAGE = ROOT / "ml/.scratch/visual-pipeline"
VERSIONS = {
    "trace": "visual-pipeline/1",
    "events": "baseline/1 or extract/2",
    "matching": "company-event-matching/1",
    "ranking": "matcher-score-news-group/1",
    "role_feed": "role-neutral/1",
    "analysis": "business-analysis/7",
    "gate": "quality-gate/4",
    "critic": "critic/7",
    "draft": "analysis-draft/2",
}


def versions_for(matcher_version):
    if matcher_version not in ("baseline", "economic/2"):
        raise ValueError("unknown matcher version")
    return {
        **VERSIONS,
        "matching": "company-event-matching/2"
        if matcher_version == "economic/2"
        else VERSIONS["matching"],
    }


STAGES = [
    ("raw_company", "Raw Company Data", "profiles"),
    ("intelligence", "Company Intelligence", "profiles"),
    ("profiles", "CompanyProfile", "profiles"),
    ("news", "News Sources / Snapshot", "news"),
    ("filter", "Filtering / Deduplication", "news"),
    ("events", "NewsEvent Extraction", "events"),
    ("features", "EventFeatures", "events"),
    ("candidates", "Candidate Generation", "pairs"),
    ("matching", "Economic Matching · rules", "pairs"),
    ("ranking", "Relevance Ranking", "pairs"),
    ("role", "Role Personalization", "pairs"),
    ("feed", "Feed Composition", "cards"),
    ("context", "Evidence Context", "contexts"),
    ("analyst", "Analyst7 · GLM Flash", "drafts"),
    ("gate", "Gate4", "drafts"),
    ("critic", "Critic7", "reviews"),
    ("final", "Final News Card", "cards"),
]
EDGES = [
    ("raw_company", "intelligence"),
    ("intelligence", "profiles"),
    ("news", "filter"),
    ("filter", "events"),
    ("events", "features"),
    ("profiles", "candidates"),
    ("features", "candidates"),
    ("candidates", "matching"),
    ("matching", "ranking"),
    ("ranking", "role"),
    ("role", "feed"),
    ("feed", "final"),
    ("matching", "context"),
    ("context", "analyst"),
    ("analyst", "gate"),
    ("gate", "critic"),
    ("critic", "final"),
]


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def stage(
    trace,
    name,
    inputs,
    outputs,
    *,
    status="success",
    rejected=(),
    latency=None,
    note="",
):
    row = next(s for s in trace["stages"] if s["id"] == name)
    row.update(
        status=status,
        inputs=inputs,
        outputs=outputs,
        rejected=list(rejected),
        input_count=len(inputs),
        output_count=len(outputs),
        rejected_count=len(rejected),
        latency_ms=latency,
        note=note,
    )


def compose(trace, company_id, role):
    """Preserve existing scores; group every event for a publication into one card."""
    pairs = [
        p for p in trace["pairs"] if p["accepted"] and p["company_id"] == company_id
    ]
    trace["matching_comparison"] = {
        version: sum(
            bool(p.get(field, p["accepted"]))
            for p in trace["pairs"]
            if p["company_id"] == company_id
        )
        for version, field in (
            ("baseline", "accepted_baseline"),
            ("economic/2", "accepted_economic"),
        )
    }
    ordered = sorted(
        pairs, key=lambda p: (-p["candidate"]["score"], p["news_id"], p["event_id"])
    )
    trace["ranking"] = [
        {
            "rank": i + 1,
            "pair_id": p["id"],
            "news_id": p["news_id"],
            "event_id": p["event_id"],
            "score": p["candidate"]["score"],
        }
        for i, p in enumerate(ordered)
    ]
    cards = {}
    for pair in ordered:
        news = trace["news_by_id"][pair["news_id"]]
        card = cards.setdefault(
            news["id"],
            {
                "id": f"card:{company_id}:{news['id']}",
                "news_id": news["id"],
                "company_id": company_id,
                "role": role,
                "title": news["title"],
                "source": news["source_id"],
                "published_at": news["published_at"],
                "url": news["url"],
                "score": pair["candidate"]["score"],
                "events": [],
                "pair_ids": [],
                "matched_features": [],
                "reasons": [],
                "limitations": [],
                "analysis_status": "not_requested",
                "published": False,
            },
        )
        card["events"].append(pair["event_id"])
        card["pair_ids"].append(pair["id"])
        card["matched_features"].extend(pair["candidate"]["matched_features"])
        card["reasons"].append(pair["candidate"]["explanation"])
        card["limitations"].extend(pair["candidate"]["limitations"])
    trace["feed"] = list(cards.values())
    for i, card in enumerate(trace["feed"]):
        card["rank"] = i + 1
        card["limitations"] = list(dict.fromkeys(card["limitations"]))
        card["matched_features"] = list(
            {f["source_ref"]: f for f in card["matched_features"]}.values()
        )
        card["lineage"] = {
            "news_id": card["news_id"],
            "event_ids": card["events"],
            "feature_ids": [f["source_ref"] for f in card["matched_features"]],
            "candidate_match_ids": card["pair_ids"],
            "ranking_version": VERSIONS["ranking"],
            "rank": card["rank"],
            "analysis_ids": [],
        }
    ids = [p["id"] for p in ordered]
    stage(
        trace,
        "ranking",
        ids,
        ids,
        note="Existing score desc; news ID / event ID tie-break. No recency or LLM reranker.",
    )
    stage(
        trace,
        "role",
        ids,
        ids,
        status="unavailable",
        note="Feed ranking is role-neutral. Role is applied only in Analyst Context.",
    )
    stage(
        trace,
        "feed",
        ids,
        [c["id"] for c in trace["feed"]],
        note="Group by news_id; base cards survive blocked analysis.",
    )
    stage(
        trace,
        "final",
        [c["id"] for c in trace["feed"]],
        [c["id"] for c in trace["feed"]],
        note="Base news cards; no automatic recommendations or publication.",
    )


class Pipeline:
    def __init__(self, storage=STORAGE):
        self.storage = Path(storage)
        self.storage.mkdir(parents=True, exist_ok=True)
        self.source = Inspector(self.storage / "source")
        self.profiles = {p["company_id"]: p for p in self.source.profiles}
        self.dataset = {
            name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in (
                ("news", ROOT / "data/news-snapshot/news.jsonl"),
                (
                    "profiles",
                    ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl",
                ),
            )
        }
        self.analyses = json.loads(
            (Path(__file__).with_name("fixtures") / "analyses.json").read_text(
                encoding="utf-8"
            )
        )["records"]
        self.live_lock = threading.Lock()
        self.run_lock = threading.Lock()
        self.storage_lock = threading.Lock()
        self.curated = json.loads(
            (Path(__file__).with_name("fixtures") / "selection.json").read_text(
                encoding="utf-8"
            )
        )
        bundle = Path(__file__).with_name("fixtures") / "demo-recordings.json.gz"
        if bundle.exists():
            for trace in json.loads(gzip.decompress(bundle.read_bytes())):
                if (
                    trace["versions"] == VERSIONS
                    and not (self.storage / f"{trace['run_id']}.json").exists()
                ):
                    # Old byte fingerprints still guard reuse in current();
                    # restored recordings remain viewable across line endings.
                    self.save(trace)

    def catalog(self):
        return clean(
            {
                "news": [n.model_dump() for n in self.source.news],
                "profiles": [
                    {
                        "company_id": p["company_id"],
                        "industry": p["raw"]["MAINOKVED_NAME"],
                        "workers": p["raw"]["AMOUNT_WORKERS_FNS_GRADATION"],
                        "products": p["derived"]["products"],
                        "countries": p["derived"]["fts"]["reported_countries"],
                    }
                    for p in self.profiles.values()
                ],
                "roles": list(Role.__args__),
                "curated": self.curated,
                "versions": VERSIONS,
                "dataset": self.dataset,
                "corpora": self.corpora(),
                "recordings": [
                    {
                        "run_id": p.stem,
                        "company_id": t["selected_company"],
                        "role": t["selected_role"],
                        "mode": t["mode"],
                        "created_at": t["created_at"],
                        "news_ids": t["input_news_ids"],
                    }
                    for p in sorted(self.storage.glob("*.json"), reverse=True)
                    if (t := self.read_record(p)).get("state") == "complete"
                ][:30],
            }
        )

    @staticmethod
    def corpora():
        from ml.event_corpus_v1.corpus import STORAGE as CORPORA

        return [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(CORPORA.glob("*/manifest.json"))
        ]

    def corpus_trace(self, name, company_id, role, matcher_version="economic/2"):
        """Replay prepared events through the unchanged matcher, with no LLM adapter."""
        from ml.event_corpus_v1.report import matching, open_corpus

        corpus = open_corpus(name)
        rows = [
            json.loads(line)
            for line in (corpus.path / "records.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        ids = [r["news_id"] for r in rows]
        if any(
            r["source"] != self.source.by_id[r["news_id"]].model_dump() for r in rows
        ):
            raise ValueError("corpus snapshot changed")
        records = {nid: corpus.get(self.source.by_id[nid]) for nid in ids}
        trace = self.new(ids, company_id, role, "local", "corpus", matcher_version)
        trace["corpus"] = json.loads(
            (corpus.path / "manifest.json").read_text(encoding="utf-8")
        )
        trace["telemetry_pending"] = True

        def provider(news):
            record = records[news.id]
            values = record["events"] if record else []
            return [NewsEvent.model_validate(e) for e in values]

        self.execute(trace, event_provider=provider)
        trace["rejected_news"] = [
            {
                "news_id": nid,
                "reason": r["status"] if r else "needs_reprocessing",
                "diagnostics": r,
            }
            for nid, r in records.items()
            if not r or r["status"] != "extracted"
        ]
        for event in trace["events"]:
            record = records[event["news_id"]]
            event["origin"] = "event corpus cache hit; no new inference"
            event["event"]["processing"]["cache_hit"] = True
            event["diagnostics"] = {
                "request": None,
                "raw_response": None,
                "schema_validation": record["validation"],
                "corpus_record": record["cache_key"],
            }
        for pair in trace["pairs"]:
            for candidate in (
                pair.get("candidate"),
                pair.get("decision", {}).get("candidate"),
            ):
                if candidate:
                    candidate["processing"]["cache_hit"] = True
        trace["corpus_matching"] = matching(
            corpus,
            [self.source.by_id[n] for n in ids],
            list(self.profiles.values()),
            version=matcher_version,
        )
        trace["model_usage"] = [
            {
                "news_id": nid,
                "usage": r.get("usage"),
                "origin": "historical corpus usage; no new inference",
            }
            for nid, r in records.items()
            if r
        ]
        stage(
            trace,
            "events",
            ids,
            [e["id"] for e in trace["events"]],
            status="replayed",
            rejected=trace["rejected_news"],
            note=f"{name}: persistent corpus cache; at most one event per news with current extractor",
        )
        trace["telemetry_pending"] = False
        trace["state"] = "complete"
        self.save(trace)
        return trace

    def save(self, trace):
        self.edge_counts(trace)
        with self.storage_lock:
            write_json(self.storage / f"{trace['run_id']}.json", clean(trace))

    def read_record(self, path):
        # Windows cannot replace a trace while another thread holds it open.
        with self.storage_lock:
            return json.loads(path.read_text(encoding="utf-8"))

    @staticmethod
    def loaded_stages(trace, ids, source):
        for row in trace["stages"]:
            if row["id"] in ids and row["status"] not in (
                "pending",
                "unavailable",
                "skipped",
            ):
                row["recorded_status"] = row.get("recorded_status", row["status"])
                row.update(status="replayed", origin=f"loaded from {source}")

    @staticmethod
    def edge_counts(trace):
        stages = {s["id"]: s for s in trace["stages"]}
        for edge in trace["edges"]:
            a, b = edge["from"], edge["to"]
            count = len(set(stages[a]["outputs"]) & set(stages[b]["inputs"]))
            if b == "candidates" and a in ("profiles", "features"):
                field = "company_id" if a == "profiles" else "event_id"
                count = len({p[field] for p in trace["pairs"]})
            if a == "critic" and b == "final":
                linked = {
                    i for c in trace["feed"] for i in c["lineage"]["analysis_ids"]
                }
                count = len(set(stages[a]["outputs"]) & linked)
            edge.update(count=count, unit=stages[a]["unit"])

    def load(self, run_id):
        if (
            not isinstance(run_id, str)
            or len(run_id) != 32
            or any(c not in "0123456789abcdef" for c in run_id)
        ):
            raise ValueError("invalid run ID")
        trace = self.read_record(self.storage / f"{run_id}.json")
        for row in trace["stages"]:
            if row["id"] in ("ranking", "role"):
                row["unit"] = "pairs"
        self.edge_counts(trace)
        if trace.get("parent_run_id"):
            self.loaded_stages(
                trace,
                {
                    "raw_company",
                    "intelligence",
                    "profiles",
                    "news",
                    "filter",
                    "events",
                    "features",
                    "candidates",
                    "matching",
                },
                trace["parent_run_id"],
            )
        for item in trace["rejected_news"]:
            diagnostics = item.get("diagnostics", {})
            if isinstance(diagnostics.get("raw_response"), str) and not isinstance(
                diagnostics.get("schema_validation"), dict
            ):
                news = NewsSnapshot.model_validate(trace["news_by_id"][item["news_id"]])
                _, checks = validate_content(
                    news,
                    diagnostics["raw_response"],
                    Processing(
                        model=EVENT_MODEL,
                        prompt_version=EVENT_PROMPT,
                        date_guessed=news.date_guessed,
                    ),
                )
                diagnostics["validation_replay"] = {
                    "origin": "offline revalidation, not historical telemetry",
                    "checks": checks,
                }
        return trace

    def current(self, trace):
        if trace["source_fingerprint"] != self.dataset or trace[
            "versions"
        ] != versions_for(trace.get("matcher_version", "baseline")):
            raise ValueError(
                "stale recording: view allowed, recomposition/analysis require matching data and versions"
            )

    def new(
        self,
        news_ids,
        company_id,
        role,
        mode,
        selection="manual",
        matcher_version="baseline",
    ):
        if (
            matcher_version not in ("baseline", "economic/2")
            or mode not in ("local", "live", "replay")
            or company_id not in self.profiles
            or role not in Role.__args__
        ):
            raise ValueError("invalid mode/company/role")
        if (
            not isinstance(news_ids, list)
            or not 1 <= len(news_ids) <= len(self.source.by_id)
            or len(set(news_ids)) != len(news_ids)
            or any(n not in self.source.by_id for n in news_ids)
        ):
            raise ValueError("select unique known news IDs within snapshot size")
        versions = versions_for(matcher_version)
        signature = fingerprint([news_ids, company_id, role, self.dataset, versions])
        trace = {
            "schema_version": VERSIONS["trace"],
            "run_id": uuid.uuid4().hex,
            "mode": mode,
            "created_at": datetime.now(UTC).isoformat(),
            "state": "pending",
            "source_fingerprint": self.dataset,
            "versions": versions,
            "signature": signature,
            "matcher_version": matcher_version,
            "selected_company": company_id,
            "selected_role": role,
            "input_news_ids": news_ids,
            "selection": selection,
            "news_by_id": {n: self.source.by_id[n].model_dump() for n in news_ids},
            "stages": [
                {
                    "id": i,
                    "label": label,
                    "unit": unit,
                    "status": "pending",
                    "inputs": [],
                    "outputs": [],
                    "rejected": [],
                    "input_count": 0,
                    "output_count": 0,
                    "rejected_count": 0,
                    "latency_ms": None,
                    "note": "",
                }
                for i, label, unit in STAGES
            ],
            "edges": [{"from": a, "to": b} for a, b in EDGES],
            "events": [],
            "pairs": [],
            "ranking": [],
            "feed": [],
            "analysis": [],
            "errors": [],
            "rejected_news": [],
            "model_usage": [],
        }
        if mode == "replay":
            for path in sorted(self.storage.glob("*.json")):
                old = self.read_record(path)
                if (
                    old.get("signature") == signature
                    and old.get("state") == "complete"
                    and old.get("mode") != "replay"
                    and not old.get("corpus")
                    and old.get("source_fingerprint") == self.dataset
                    and old.get("versions") == versions
                ):
                    saved = copy.deepcopy(old)
                    saved.update(
                        run_id=trace["run_id"],
                        mode="replay",
                        replay_of=old["run_id"],
                        created_at=trace["created_at"],
                    )
                    self.loaded_stages(
                        saved, {s["id"] for s in saved["stages"]}, old["run_id"]
                    )
                    self.save(saved)
                    return saved
            trace["state"] = "complete"
            stage(trace, "news", news_ids, news_ids, status="precomputed")
            stage(
                trace,
                "events",
                news_ids,
                [],
                status="requires_live_inference",
                note="No complete recording matches inputs, dataset and versions. Use Local or explicit Live.",
            )
        self.save(trace)
        return trace

    @contextmanager
    def live(self, run_id):
        from ml.event_corpus_v1.locking import writer_lock

        if not self.live_lock.acquire(blocking=False):
            raise ValueError("live_already_running")
        lock = ROOT / "ml/.scratch/ml-quality-research/visual-pipeline.guard"
        try:
            lock.parent.mkdir(parents=True, exist_ok=True)
            directory = lock.parent / f"ml04-{run_id}"
            directory.mkdir(exist_ok=False)
            with writer_lock(lock), smoke_client() as client:
                live = Live(
                    client, api_key(), Ledger(lock.parent / "ledger.sqlite3"), directory
                )
                if live.balance() <= 70 or live.reset_at is None:
                    raise ValueError("gateway_balance_unavailable_or_exhausted")
                yield live
        finally:
            self.live_lock.release()

    def execute(self, trace, *, event_provider=None, complete=None):
        if trace["mode"] == "replay":
            return trace
        if trace["mode"] == "live" and complete is None:
            try:
                with self.live(trace["run_id"]) as live:
                    trace["telemetry_pending"] = True
                    try:
                        result = self.execute(
                            trace,
                            complete=lambda body, cid: live.complete(
                                body, cid, prompt_version=EVENT_PROMPT
                            ),
                        )
                    finally:
                        trace["gateway"] = live.budgets
                        trace["model_usage"] = [
                            json.loads(p.read_text(encoding="utf-8"))
                            for p in sorted(live.output.glob("attempt-*.json"))
                        ]
                        trace["telemetry_pending"] = False
                    result["state"] = "complete"
                    self.save(result)
                    return result
            except (ValueError, OSError) as exc:
                trace["errors"].append(
                    {
                        "stage": "events",
                        "code": str(exc)
                        if isinstance(exc, ValueError)
                        else "local_io_error",
                    }
                )
                stage(
                    trace,
                    "events",
                    trace["input_news_ids"],
                    [],
                    status="error",
                    note="Live stopped; no retry/fallback.",
                )
                trace["state"] = "error"
                self.save(trace)
                return trace
        trace["state"] = "running"
        start = time.perf_counter()
        ids = list(self.profiles)
        for name in ("raw_company", "intelligence", "profiles"):
            stage(
                trace,
                name,
                ids,
                ids,
                status="precomputed",
                note="Loaded and validated existing profile artifact; intelligence was not rerun.",
            )
        stage(trace, "news", trace["input_news_ids"], trace["input_news_ids"])
        self.save(trace)
        kept, seen = [], {}
        for nid in trace["input_news_ids"]:
            news = self.source.by_id[nid]
            keys = (news.url, " ".join(news.title.casefold().split()))
            duplicate = next((seen[k] for k in keys if k in seen), None)
            if duplicate and trace.get("selection") != "corpus":
                trace["rejected_news"].append(
                    {
                        "news_id": nid,
                        "reason": "exact_duplicate",
                        "duplicate_of": duplicate,
                        "origin": "demo-exact-title-url/1",
                    }
                )
            else:
                kept.append(nid)
                seen.update({k: nid for k in keys})
        stage(
            trace,
            "filter",
            trace["input_news_ids"],
            kept,
            rejected=trace["rejected_news"],
            note="Exact URL OR case-folded title only; semantic dedup not implemented.",
        )
        self.save(trace)
        event_errors = []
        for nid in kept:
            news = self.source.by_id[nid]
            began = time.perf_counter()
            diagnostics = {
                "request": None,
                "raw_response": None,
                "schema_validation": "not available",
            }
            try:
                if event_provider is not None:
                    events = event_provider(news)
                    origin = "injected provider; tests only"
                elif complete is not None:
                    body = event_request(news)
                    diagnostics["request"] = body
                    raw = complete(body, nid)
                    diagnostics["raw_response"] = raw
                    event, checks = validate_content(
                        news,
                        raw,
                        Processing(
                            model=EVENT_MODEL,
                            prompt_version=EVENT_PROMPT,
                            date_guessed=news.date_guessed,
                            attempts=1,
                        ),
                    )
                    diagnostics["schema_validation"] = checks
                    if event is None:
                        raise ValueError("invalid_response")
                    events = [event]
                    origin = "live_llm"
                else:
                    events = [baseline(news)]
                    origin = "executed offline-keyword-baseline; no LLM"
                    diagnostics["schema_validation"] = "pass"
                for event in events:
                    event = NewsEvent.model_validate(event.model_dump())
                    checked(event, news)
                    if event.status == "insufficient_data":
                        event_errors.append(
                            {
                                "news_id": nid,
                                "reason": "insufficient_data",
                                "details": event.information_gaps,
                            }
                        )
                        continue
                    eid = f"event:{nid}:{fingerprint(event.model_dump())[:12]}"
                    if any(e["id"] == eid for e in trace["events"]):
                        continue
                    trace["events"].append(
                        {
                            "id": eid,
                            "news_id": nid,
                            "event": event.model_dump(),
                            "origin": origin,
                            "diagnostics": diagnostics,
                            "latency_ms": (time.perf_counter() - began) * 1000,
                        }
                    )
                if not events:
                    event_errors.append(
                        {
                            "news_id": nid,
                            "reason": "zero_events",
                            "origin": "provider result",
                        }
                    )
            except (ValueError, TypeError) as exc:
                if not isinstance(diagnostics["schema_validation"], dict):
                    diagnostics["schema_validation"] = "failed"
                event_errors.append(
                    {
                        "news_id": nid,
                        "reason": "extraction_failed",
                        "error_type": type(exc).__name__,
                        "diagnostics": diagnostics,
                    }
                )
                if str(exc).startswith(("gateway_", "research_stopped")):
                    trace["errors"].append({"stage": "events", "code": str(exc)})
                    break
            stage(
                trace,
                "events",
                kept,
                [e["id"] for e in trace["events"]],
                status="running",
                rejected=event_errors,
                note="Local baseline"
                if trace["mode"] == "local"
                else "Live extract/2; no fallback",
            )
            self.save(trace)
        stage(
            trace,
            "events",
            kept,
            [e["id"] for e in trace["events"]],
            rejected=event_errors,
            status="error"
            if trace["errors"]
            else "partial"
            if event_errors
            else "baseline"
            if trace["mode"] == "local"
            else "success",
            note="Provider returns 0..N events; current extract/2 contract returns at most one. No fabricated splits.",
        )
        trace["rejected_news"].extend(event_errors)
        stage(
            trace,
            "features",
            [e["id"] for e in trace["events"]],
            [e["id"] for e in trace["events"]],
            note="Existing assemble gazetteer + quote-backed tag_evidence; not semantic feature completeness.",
        )
        self.save(trace)
        began = time.perf_counter()
        for event_row in trace["events"]:
            event = NewsEvent.model_validate(event_row["event"])
            for profile in self.profiles.values():
                decision = decide(profile, event, self.source.by_id[event.news_id])
                baseline_cards = rank(profile, [event], self.source.by_id)
                found = (
                    baseline_cards
                    if trace.get("matcher_version", "baseline") == "baseline"
                    else ([decision["candidate"]] if decision["accepted"] else [])
                )
                pair = {
                    "id": f"pair:{event_row['id']}:{profile['company_id']}",
                    "event_id": event_row["id"],
                    "news_id": event.news_id,
                    "company_id": profile["company_id"],
                    "accepted": bool(found),
                    "accepted_baseline": bool(baseline_cards),
                    "accepted_economic": decision["accepted"],
                    "decision": decision,
                    "candidate": found[0] if found else None,
                    "reason": found[0]["explanation"]
                    if found
                    else "; ".join(decision["reason_codes"]),
                    "diagnostic_warning": "Matching validates features and quotes, not economic causality. Product flags do not prove debt; FTS country does not prove commodity/route exposure.",
                }
                trace["pairs"].append(pair)
        accepted = [p["id"] for p in trace["pairs"] if p["accepted"]]
        rejected = [
            {"id": p["id"], "reason": p["reason"]}
            for p in trace["pairs"]
            if not p["accepted"]
        ]
        stage(
            trace,
            "candidates",
            [p["id"] for p in trace["pairs"]],
            accepted,
            rejected=rejected,
            latency=(time.perf_counter() - began) * 1000,
            note="Fused with matching.rank; not a second independent algorithm.",
        )
        stage(
            trace,
            "matching",
            accepted,
            accepted,
            note="Same matcher decision, no additional semantic verifier. Rejected pairs inspectable in Candidate Generation.",
        )
        compose(trace, trace["selected_company"], trace["selected_role"])
        trace["state"] = "running" if trace.get("telemetry_pending") else "complete"
        trace["latency_ms"] = (time.perf_counter() - start) * 1000
        self.save(trace)
        return trace

    def select(self, data):
        kind = data.get("selection", "curated")
        if kind == "manual":
            return data.get("news_ids", [])
        count = data.get("count", 10)
        if type(count) is not int or not 1 <= count <= len(self.source.by_id):
            raise ValueError("invalid news count")
        if kind == "curated":
            curated = self.curated["news_ids"]
            return (curated + sorted(set(self.source.by_id) - set(curated)))[:count]
        if kind == "seed":
            seed = data.get("seed", 42)
            if type(seed) is not int or not -(2**31) <= seed < 2**31:
                raise ValueError("invalid seed")
            return random.Random(seed).sample(sorted(self.source.by_id), count)
        raise ValueError("invalid selection")

    def recompose(self, run_id, company_id, role):
        if company_id not in self.profiles or role not in Role.__args__:
            raise ValueError("invalid company/role")
        trace = self.load(run_id)
        self.current(trace)
        if trace["state"] != "complete":
            raise ValueError("run not complete")
        trace.update(
            parent_run_id=run_id,
            run_id=uuid.uuid4().hex,
            selected_company=company_id,
            selected_role=role,
            mode="local",
            created_at=datetime.now(UTC).isoformat(),
            analysis=[],
        )
        self.loaded_stages(
            trace,
            {
                "raw_company",
                "intelligence",
                "profiles",
                "news",
                "filter",
                "events",
                "features",
                "candidates",
                "matching",
            },
            run_id,
        )
        trace["signature"] = fingerprint(
            [trace["input_news_ids"], company_id, role, self.dataset, trace["versions"]]
        )
        for row in trace["stages"]:
            if row["id"] in ("context", "analyst", "gate", "critic"):
                row.update(
                    status="pending",
                    input_count=0,
                    output_count=0,
                    rejected_count=0,
                    inputs=[],
                    outputs=[],
                    rejected=[],
                    latency_ms=None,
                )
        compose(trace, company_id, role)
        self.save(trace)
        return trace

    def analyze(self, trace, pair_id, *, live=False, complete=None):
        self.current(trace)
        pair = next(p for p in trace["pairs"] if p["id"] == pair_id and p["accepted"])
        event = NewsEvent.model_validate(
            next(e["event"] for e in trace["events"] if e["id"] == pair["event_id"])
        )
        applicability = decide(
            self.profiles[pair["company_id"]],
            event,
            self.source.by_id[pair["news_id"]],
        )
        if not applicability["accepted"]:
            raise ValueError(
                "economic applicability required before business analysis: "
                + ",".join(applicability["reason_codes"])
            )
        context = upgrade_context(
            build_context(
                self.source.by_id[pair["news_id"]],
                event,
                pair["candidate"],
                self.profiles[pair["company_id"]],
                trace["selected_role"],
            )
        )
        identifier = uuid.uuid4().hex
        record = {
            "id": identifier,
            "pair_id": pair_id,
            "company_id": pair["company_id"],
            "role": trace["selected_role"],
            "context": context.model_dump(),
            "fingerprint": input_fingerprint(context),
            "status": "requires_live_inference",
            "trace": None,
            "origin": "not available",
        }
        body = request("analysis", context, model=MODEL)
        recordings = list(self.analyses)
        for path in sorted(self.storage.glob("*.json")):
            saved_run = self.read_record(path)
            if (
                saved_run.get("source_fingerprint") == self.dataset
                and saved_run.get("versions") == trace["versions"]
            ):
                recordings.extend(
                    {"source": str(path), "trace": a["trace"]}
                    for a in saved_run["analysis"]
                    if a.get("trace")
                    and a["origin"] in ("live_llm", "exact_saved_replay")
                )
        cached = next(
            (
                r
                for r in recordings
                if r["trace"]["context"] == context.model_dump()
                and r["trace"]["analysis"]["request"] == body
                and r["trace"].get("gate_version") == "quality-gate/4"
                and r["trace"].get("model") == MODEL
                and r["trace"].get("critic_model") == MODEL
                and r["trace"].get("prompt_version") == VERSIONS["analysis"]
                and r["trace"].get("final_draft", {}).get("schema_version")
                == VERSIONS["draft"]
                and (
                    not r["trace"].get("critic")
                    or r["trace"]["critic"]["request"]
                    == request(
                        "critic",
                        context,
                        DraftV2.model_validate(r["trace"]["final_draft"]),
                        model=MODEL,
                    )
                )
            ),
            None,
        )
        began = time.perf_counter()
        stage(trace, "context", [pair_id], [record["fingerprint"]])
        stage(trace, "analyst", [record["fingerprint"]], [], status="running")
        for downstream in ("gate", "critic"):
            stage(
                trace,
                downstream,
                [],
                [],
                status="pending",
                note="Not reached in current analysis attempt",
            )
        self.save(trace)
        if live and complete is None:
            try:
                with self.live(identifier) as gateway:
                    result = self.analyze(
                        trace,
                        pair_id,
                        live=True,
                        complete=lambda b: gateway.complete(
                            b,
                            pair_id,
                            prompt_version="business-analysis/7"
                            if b["response_format"]["json_schema"]["name"] == "analysis"
                            else "critic/7",
                        ),
                    )
                    result["gateway"] = gateway.budgets
                    result["model_usage"].extend(
                        json.loads(p.read_text(encoding="utf-8"))
                        for p in sorted(gateway.output.glob("attempt-*.json"))
                    )
                    self.save(result)
                    return result
            except (ValueError, OSError) as exc:
                record.update(status="error", error=type(exc).__name__)
        elif complete is not None or cached:
            try:
                if complete is None:
                    saved = cached["trace"]
                    requests = [saved["analysis"]] + (
                        [saved["critic"]] if saved.get("critic") else []
                    )
                    responses = iter(requests)

                    def complete(actual):
                        old = next(responses)
                        if actual != old["request"]:
                            raise ValueError(
                                "saved request version/fingerprint mismatch"
                            )
                        return old["response"]

                calls = []
                record["calls"] = calls
                dispatch = complete

                def recorded(actual):
                    call = {"request": actual}
                    calls.append(call)
                    began_call = time.perf_counter()
                    try:
                        call["response"] = dispatch(actual)
                        return call["response"]
                    except ValueError as exc:
                        call["error"] = type(exc).__name__
                        raise
                    finally:
                        call["latency_ms"] = (time.perf_counter() - began_call) * 1000

                result = run(context, recorded, model=MODEL)
                record.update(
                    status=result["verification_status"],
                    trace=result,
                    origin="live_llm" if live else "exact_saved_replay",
                    source=cached.get("source") if cached and not live else None,
                )
            except (ValueError, StopIteration) as exc:
                record.update(status="error", error=type(exc).__name__)
        record["latency_ms"] = (time.perf_counter() - began) * 1000
        trace["analysis"].append(record)
        result = record["trace"]
        stage(
            trace,
            "analyst",
            [record["fingerprint"]],
            [identifier] if result else [],
            status="success" if result else record["status"],
            note=record["origin"],
            latency=(record.get("calls") or [{}])[0].get("latency_ms"),
        )
        if result:
            findings = result["deterministic_findings"]
            stage(
                trace,
                "gate",
                [identifier],
                [] if findings else [identifier],
                status="filtered" if findings else "success",
                rejected=findings,
            )
            stage(
                trace,
                "critic",
                [identifier] if not findings else [],
                [identifier] if result["critic"] else [],
                status="success" if result["critic"] else "skipped",
                note="Skipped on deterministic Gate failure"
                if findings
                else "Actual Critic7, not publication approval",
            )
        for card in trace["feed"]:
            if pair_id in card["pair_ids"]:
                card["analysis_status"] = record["status"]
                card["lineage"]["analysis_ids"].append(identifier)
        self.save(trace)
        return trace
