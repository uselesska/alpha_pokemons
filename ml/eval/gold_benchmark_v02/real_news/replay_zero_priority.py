"""Re-evaluate applicability on the frozen publications with zero saved cards."""

import fcntl
import json
import signal
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlsplit

from ml.eval.discovery_v3.rules import REGIONAL_CONFIG, score_event
from ml.eval.gold_benchmark_v02.real_news import worker
from ml.eval.gold_benchmark_v02.real_news.applicability import (
    prepare_check,
    prepare_exact_check,
)
from ml.fulltext_recommendations import features
from ml.fulltext_recommendations.contracts import News
from ml.mvp_integration.corpus_events import build
from ml.night_event_corpus.contracts import Light, align_evidence, check_evidence
from ml.night_event_corpus.contracts import News as CorpusNews
from ml.night_event_corpus.pipeline import run_pipeline
from ml.semantic_feed_v1.semantic import MODEL, fingerprint

ROOT = Path("/run-data")
INPUTS = (Path("/regional"), Path("/baseline94"))
AS_OF = "2026-11-26"
PAIR_LIMIT_PER_PUBLICATION = 2
VERSION = "zero-card-applicability-replay/1"


def url_key(value):
    p = urlsplit(value)
    return (
        (p.hostname or "").removeprefix("www."),
        p.path.strip("/").casefold(),
        p.query,
    )


def cohort():
    cases = []
    seen = set()
    sums = {}
    for path in INPUTS:
        versions = {
            v["news_id"]: v for v in worker.rows(path / "inputs/news_versions.jsonl")
        }
        with_cards = {
            row["news_id"]
            for f in (path / "roles").glob("*.json")
            if (row := worker.read(f)).get("card")
        }
        inputs = worker.rows(path / "inputs/news.jsonl")
        sums[path.name] = {"inputs": len(inputs), "with_saved_cards": len(with_cards)}
        for raw in inputs:
            src = News.model_validate(raw)
            version = versions[src.id]
            if url_key(src.url) in seen:
                raise ValueError("duplicate_source_between_slices")
            seen.add(url_key(src.url))
            if fingerprint(src.model_dump()) != version["fingerprint"]:
                raise ValueError("source_hash_mismatch")
            if src.id not in with_cards:
                cases.append((path, version, src))
    if len(cases) != 205 or len(seen) != 207:
        raise ValueError("unexpected_zero_card_cohort_size")
    return cases, sums


def saved_responses():
    saved = defaultdict(lambda: defaultdict(dict))
    for path in INPUTS:
        for f in (path / "requests").glob("*/*.receipt.json"):
            r = worker.read(f)
            stage = r["stage"]
            if not stage.startswith("corpus_") or r.get("outcome") != "ok":
                continue
            q = worker.read(f.with_name(f.name.replace(".receipt.", ".reservation.")))
            try:
                raw = json.loads(r["content"])
            except (TypeError, ValueError):
                continue
            saved[path.name][q["scope"]][stage[7:]] = raw
    return saved


class Replay:
    def __init__(self, paid, retry_invalid=False):
        self.cases, self.source_totals = cohort()
        self.saved = saved_responses()
        self.profiles = {
            p["company_id"]: p
            for p in worker.rows(INPUTS[0] / "inputs/company_profiles.jsonl")
        }
        old = {
            p["company_id"]: fingerprint(p)
            for p in worker.rows(INPUTS[1] / "inputs/company_profiles.jsonl")
        }
        if old != {uid: fingerprint(p) for uid, p in self.profiles.items()}:
            raise ValueError("profile_snapshots_disagree")
        self.features = {uid: features(p) for uid, p in self.profiles.items()}
        self.gateway = worker.Gateway() if paid else None
        self.retry_invalid = retry_invalid
        if self.gateway:
            self.gateway.progress = self.progress
        self.state = {
            "phase": "freeze",
            "started_at": worker.now(),
            "articles_total": 205,
            "articles_done": 0,
            "events": 0,
            "exact_cards": 0,
            "paid_pairs_done": 0,
            "paid_pairs_total": 0,
            "additional_cards": 0,
        }

    def progress(self, status="running", **extra):
        worker.write(
            ROOT / "progress.json",
            {
                **self.state,
                **extra,
                "status": status,
                "updated_at": worker.now(),
                "gateway": dict(self.gateway.stats) if self.gateway else {},
            },
        )

    def corpus(self, path, version, src):
        document = CorpusNews.model_validate(src.model_dump())
        old = self.saved[path.name].get(src.id, {})
        number = version["news_version_id"]
        summary = version["source_quality"] == "source_verified_summary"

        def replay():
            return run_pipeline(
                document,
                number,
                lambda spec: old[spec["stage"]],
                "stored",
                "stored",
                reference_summary=summary,
            )

        try:
            record = replay()
        except (ValueError, TypeError, KeyError):
            record = {"status": "saved_response_unusable", "events": []}
        if (
            record["events"]
            or record["status"] in {"skipped", "quarantined"}
            or not self.gateway
        ):
            return record

        light_fallback_spans = []

        def verify_light(raw, span):
            light = Light.model_validate(raw)
            align_evidence(light.evidence, document, span)
            check_evidence(light.evidence, document, span)
            if light.decision == "PASS" and not light.evidence:
                raise ValueError("light_pass_without_evidence")
            return light.model_dump()

        def infer(spec):
            step = spec["stage"]
            span = (spec["input"]["chunk_start"], spec["input"]["chunk_end"])
            if step == "light" and step in old:
                try:
                    return verify_light(old[step], span)
                except ValueError:
                    pass
            body = {
                "model": MODEL,
                "temperature": 0,
                "stream": False,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": spec["system"]},
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "schema": spec["schema"],
                                "source": spec["input"],
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            }
            response = self.gateway.submit(
                "replay_corpus_" + step, [VERSION, path.name, src.id], body
            )
            if step != "light":
                return json.loads(response)
            try:
                return verify_light(json.loads(response), span)
            except ValueError:
                light_fallback_spans.append(span)
                return {
                    "decision": "UNCERTAIN",
                    "reason": "Light evidence could not be verified",
                    "evidence": [],
                }

        try:
            result = run_pipeline(
                document, number, infer, MODEL, MODEL, reference_summary=summary
            )
            if light_fallback_spans:
                result["light_fallback_spans"] = light_fallback_spans
            return result
        except (ValueError, TypeError, KeyError) as exc:
            return {
                "status": "reextract_failed",
                "error": type(exc).__name__,
                "light_fallback_spans": light_fallback_spans,
                "events": [],
            }

    def run(self):
        sources = [
            {
                "slice": p.name,
                "news_version_id": v["news_version_id"],
                "news_id": n.id,
                "source_hash": v["fingerprint"],
                "url": n.url,
            }
            for p, v, n in self.cases
        ]
        frozen = ROOT / "frozen.json"
        manifest = {
            "version": VERSION,
            "as_of": AS_OF,
            "sources": sources,
            "counts": self.source_totals,
            "profile_count": len(self.profiles),
            "pair_budget_per_publication": PAIR_LIMIT_PER_PUBLICATION,
        }
        if frozen.exists() and worker.read(frozen) != manifest:
            raise ValueError("cohort_changed")
        worker.write(frozen, manifest)
        statuses = Counter()
        exact = {}
        discovered = []
        report = []
        self.state["phase"] = "corpus_and_exact_priority"
        for path, version, src in self.cases:
            key = fingerprint([path.name, src.id])
            file = ROOT / "extractions" / (key + ".json")
            self.progress()
            record = worker.read(file) if file.exists() else None
            if record is None or (
                self.retry_invalid and record["status"] == "reextract_failed"
            ):
                record = self.corpus(path, version, src)
                worker.write(file, record)
            statuses[record["status"]] += 1
            candidates = {}
            article_exact = set()
            for item in record["events"]:
                event = build(item["payload"], src, item["key"])
                if event is None:
                    continue
                self.state["events"] += 1
                for uid, p in self.profiles.items():
                    scope = [VERSION, path.name, event["event_id"], uid]
                    task = prepare_exact_check(event, src, self.features[uid], scope)
                    if task["status"] == "candidate":
                        exact.setdefault(
                            (key, uid, task["card"]["selection_rule"]), task
                        )
                        article_exact.add(uid)
                    outcome = score_event(src, event, p, REGIONAL_CONFIG)
                    if outcome["route"] in ("review", "high"):
                        rank = (outcome["route"] == "high", outcome["score"])
                        if uid not in candidates or rank > candidates[uid][0]:
                            candidates[uid] = (rank, event)
            side = sorted(
                (
                    (rank, event, uid)
                    for uid, (rank, event) in candidates.items()
                    if uid not in article_exact
                ),
                key=lambda r: (not r[0][0], -r[0][1], fingerprint([key, r[2]])),
            )
            discovered.extend(
                (path.name, key, event, src, uid)
                for _, event, uid in side[:PAIR_LIMIT_PER_PUBLICATION]
            )
            report.append(
                {
                    "source": src.id,
                    "url": src.url,
                    "slice": path.name,
                    "version": version["news_version_id"],
                    "corpus": record["status"],
                    "events": len(record["events"]),
                    "exact_companies": len(article_exact),
                    "eligible_companies": len(candidates),
                    "selected_review": min(len(side), PAIR_LIMIT_PER_PUBLICATION),
                }
            )
            self.state["articles_done"] += 1
            self.state["exact_cards"] = len(exact)
        worker.write(ROOT / "article-outcomes.json", report)
        worker.write(ROOT / "exact-checks.json", list(exact.values()))
        worker.write(
            ROOT / "offline-summary.json",
            {
                "articles": 205,
                "sources": self.source_totals,
                "events": self.state["events"],
                "corpus_status": dict(statuses),
                "exact_checks": len(exact),
                "articles_with_exact_checks": len({k[0] for k in exact}),
                "exact_by_rule": dict(Counter(k[2] for k in exact)),
                "pending_paid_pairs": len(discovered),
                "articles_with_discovery_candidate": sum(
                    bool(r["eligible_companies"]) for r in report
                ),
            },
        )
        self.state.update(phase="typed_applicability", paid_pairs_total=len(discovered))
        self.progress()
        status = Counter()
        cards = []
        if self.gateway:
            for slice_name, key, event, src, uid in discovered:
                scope = [VERSION, slice_name, event["event_id"], uid]
                file = ROOT / "reviews" / (fingerprint(scope) + ".json")
                if file.exists():
                    result = worker.read(file)
                else:
                    result = prepare_check(
                        event,
                        src,
                        self.features[uid],
                        self.gateway.submit,
                        scope,
                        as_of=AS_OF,
                    )
                    worker.write(file, result)
                status[result["status"]] += 1
                if result["status"] == "candidate":
                    cards.append(result)
                self.state["paid_pairs_done"] += 1
                self.state["additional_cards"] = len(cards)
                self.progress()
        worker.write(
            ROOT / "completion.json",
            {
                **worker.read(ROOT / "offline-summary.json"),
                "reviewed_paid_pairs": self.state["paid_pairs_done"],
                "paid_outcomes": dict(status),
                "additional_cards": len(cards),
                "total_checks": len(cards) + len(exact),
                "articles_with_checks": len(
                    {d["card"]["source_url"] for d in [*exact.values(), *cards]}
                ),
                "gateway": dict(self.gateway.stats) if self.gateway else {},
            },
        )
        self.state["phase"] = "complete"
        self.progress("complete")


def main():
    worker.ROOT = ROOT
    signal.signal(signal.SIGTERM, worker.stop)
    signal.signal(signal.SIGINT, worker.stop)
    with (ROOT / "worker.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run = Replay("--paid" in sys.argv, "--retry-invalid" in sys.argv)
        try:
            run.run()
        except InterruptedError as exc:
            run.progress("paused", error=str(exc))
        except Exception as exc:
            run.progress("failed", error=str(exc) or type(exc).__name__)
            raise


if __name__ == "__main__":
    main()
