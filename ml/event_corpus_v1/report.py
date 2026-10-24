"""Reproducible offline quality and matching summaries; never inference."""

import argparse
import json
from collections import Counter
from pathlib import Path

from ml.company_event_matching_v1.matching import load_profiles, rank
from ml.news_events_v1.contracts import Extraction, Fact, NewsEvent, Processing
from ml.news_events_v1.pipeline import assemble, write_json

from .corpus import ROOT, STORAGE, Corpus


def open_corpus(name, storage=STORAGE):
    # Validate the name before accessing any filesystem path.
    import re

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise ValueError("invalid corpus name")
    config = json.loads((storage / name / "config.json").read_text(encoding="utf-8"))
    return Corpus(name, config, storage)


def quality(corpus, examples):
    rows = []
    for example in examples:
        from ml.news_events_v1.contracts import NewsSnapshot

        news = NewsSnapshot.model_validate(example["news"])
        record = corpus.get(news)
        if not record:
            continue
        value = next(iter(record["events"]), None) or record.get("abstention")
        raw = {}
        reference = record.get("raw_response_path")
        if reference:
            path = (ROOT / reference).resolve()
            if not path.is_relative_to(ROOT / "ml/.scratch"):
                raise ValueError("raw response outside local artifact directory")
            attempt = json.loads(path.read_text(encoding="utf-8"))
            try:
                raw = json.loads(attempt.get("response") or "{}")
                if not isinstance(raw, dict):
                    raw = {}
            except ValueError:
                raw = {}
        checks = record.get("validation", {})
        expected_types = example.get("event_types", [])
        expected_modalities = example.get("assertion_statuses", [])
        answerable = example.get("answerable")
        source_facts = [
            Fact(field=field, quote=text[:1000], assertion_status="uncertain")
            for field in ("title", "lead")
            if (text := getattr(news, field))
        ]
        source_tags = assemble(
            news,
            Extraction(
                status="ok",
                event_type="other",
                assertion_status="uncertain",
                summary=None,
                facts=source_facts,
                information_gaps=[],
            ),
            Processing(
                model="rule-coverage-reference",
                prompt_version="not-inference",
                date_guessed=news.date_guessed,
            ),
        )
        expected = {(t.kind, t.value) for t in source_tags.tag_evidence}
        observed = {
            (t["kind"], t["value"]) for t in (value or {}).get("tag_evidence", [])
        }
        rows.append(
            {
                "news_id": news.id,
                "has_lead": bool(news.lead.strip()),
                "status": record["status"],
                "schema_valid": checks.get("pydantic") == "PASS",
                "evidence_valid": checks.get("evidence") == "PASS",
                "has_semantic_label": answerable is not None,
                "raw_event_type_correct": raw.get("event_type") in expected_types
                and answerable is True,
                "raw_modality_correct": raw.get("assertion_status")
                in expected_modalities
                and answerable is True,
                "event_type_correct": bool(
                    answerable is True
                    and record["status"] == "extracted"
                    and value
                    and value["event_type"] in expected_types
                ),
                "modality_correct": bool(
                    answerable is True
                    and record["status"] == "extracted"
                    and value
                    and value["assertion_status"] in expected_modalities
                ),
                "answerable": answerable,
                "correct_abstention": record["status"] == "insufficient_data"
                and answerable is False,
                "false_positive_event": record["status"] == "extracted"
                and answerable is False,
                "false_abstention": record["status"] == "insufficient_data"
                and answerable is True,
                "has_features": bool(value and value.get("tag_evidence")),
                "source_gazetteer_tags": len(expected),
                "retained_gazetteer_tags": len(expected & observed),
                "usage": record.get("usage"),
                "latency_seconds": record.get("latency_seconds"),
                "error": record.get("error"),
            }
        )
    groups = {}
    for group in ("all", "with_lead", "title_only"):
        selected = [
            r for r in rows if group == "all" or r["has_lead"] == (group == "with_lead")
        ]
        groups[group] = {
            "count": len(selected),
            "semantic_labeled_sources": sum(r["has_semantic_label"] for r in selected),
            "answerable_sources": sum(r["answerable"] is True for r in selected),
            **{
                key: sum(r[key] for r in selected)
                for key in (
                    "schema_valid",
                    "evidence_valid",
                    "raw_event_type_correct",
                    "raw_modality_correct",
                    "event_type_correct",
                    "modality_correct",
                    "correct_abstention",
                    "false_positive_event",
                    "false_abstention",
                    "has_features",
                    "source_gazetteer_tags",
                    "retained_gazetteer_tags",
                )
            },
            "extracted": sum(r["status"] == "extracted" for r in selected),
        }
    usages = [r["usage"] for r in rows if r["usage"]]
    return {
        "name": corpus.path.name,
        "config": corpus.config,
        "groups": groups,
        "rows": rows,
        "evaluation": "AI-assisted labels with three user-reviewed cases; not human gold",
        "tokens": sum(u.get("total_tokens", 0) for u in usages),
        "reported_cost": sum(u.get("cost", 0) or 0 for u in usages),
        "cost_unit": "provider unit; currency unverified",
        "latency_seconds": sum(r["latency_seconds"] or 0 for r in rows),
        "semantic_hallucinations": "not exhaustively human-reviewed; evidence rejection is a separate proxy",
        "feature_metric": "Retained quote-backed gazetteer tags / dictionary tags in source (first 1000 characters per field; current snapshot titles <=150); dictionary recall, not semantic exposure completeness",
    }


def matching(corpus, news, profiles, *, version="baseline"):
    by_id = {n.id: n for n in news}
    records = [r for n in news if (r := corpus.get(n))]
    events = [NewsEvent.model_validate(e) for r in records for e in r["events"]]
    cards = [
        card
        for profile in profiles
        for card in rank(profile, events, by_id, version=version)
    ]
    counts = Counter(c["company_id"] for c in cards)
    types = Counter(e.event_type for e in events)
    covered = Counter(e.event_type for e in events if e.tag_evidence)
    accepted_news = {c["news_id"] for c in cards}
    reasons = Counter()
    for e in events:
        if e.news_id not in accepted_news:
            reasons[
                "no_quote_backed_features"
                if not e.tag_evidence
                else "no_existing_rule_or_company_feature_intersection"
            ] += len(profiles)
    reasons["company_feature_intersection_absent"] += (
        len(events) * len(profiles) - len(cards) - sum(reasons.values())
    )
    if version == "economic/2":
        from ml.company_event_matching_v1.quality import decide

        reasons = Counter(
            d["reason_codes"][0]
            for profile in profiles
            for event in events
            if not (d := decide(profile, event, by_id[event.news_id]))["accepted"]
        )
    ordered = sorted(cards, key=lambda c: (-c["score"], c["company_id"], c["news_id"]))
    return {
        "corpus": corpus.path.name,
        "matcher_version": version,
        "events": len(events),
        "event_types": dict(types),
        "events_with_tag_evidence_by_type": dict(covered),
        "events_with_any_match_by_type": dict(
            Counter(e.event_type for e in events if e.news_id in accepted_news)
        ),
        "pairs_considered": len(events) * len(profiles),
        "accepted_pairs": len(cards),
        "companies": len(profiles),
        "companies_with_matches": len(counts),
        "matched_news_ids": sorted(accepted_news),
        "news_per_company": {
            p["company_id"]: counts[p["company_id"]] for p in profiles
        },
        "zero_match_companies": [
            p["company_id"] for p in profiles if not counts[p["company_id"]]
        ],
        "rejection_diagnostics": dict(reasons),
        "rejection_note": "Post-hoc rule diagnostics, not new matcher reason codes; not independent economic validation",
        "strong_examples": ordered[:3],
        "weak_examples": ordered[-3:],
        "evidence_limits": "Scores measure rule overlap; product flags do not establish debt, geography does not establish commodity exposure",
    }


def inventory(corpus, news):
    ids = {
        json.loads(line)["news_id"]
        for line in (corpus.path / "records.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    }
    records = [corpus.get(n) for n in news if n.id in ids]
    usages = [r["usage"] for r in records if r and r.get("usage")]
    return {
        "total": len(ids),
        "statuses": dict(
            Counter(r["status"] if r else "needs_reprocessing" for r in records)
        ),
        "schema_valid": sum(
            bool(r and r.get("validation", {}).get("pydantic") == "PASS")
            for r in records
        ),
        "evidence_valid": sum(
            bool(r and r.get("validation", {}).get("evidence") == "PASS")
            for r in records
        ),
        "known_tokens": sum(u.get("total_tokens", 0) for u in usages),
        "reported_cost": sum(u.get("cost", 0) or 0 for u in usages),
        "cost_unit": "provider-reported; currency unverified",
        "attempts_referenced": len(
            {r["attempt_id"] for r in records if r and r.get("attempt_id") is not None}
        ),
        "attempts_without_usage": sum(
            bool(r and r.get("attempt_id") is not None and not r.get("usage"))
            for r in records
        ),
        "latency_seconds": sum(r.get("latency_seconds") or 0 for r in records if r),
        "note": "Includes reused historical attempts; do not add this usage again to benchmark totals",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--names", nargs="+", required=True)
    parser.add_argument("--matching", action="store_true")
    parser.add_argument(
        "--labels", type=Path, default=ROOT / "ml/event_corpus_v1/benchmark.json"
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "ml/event_corpus_v1/results.json"
    )
    args = parser.parse_args()
    from ml.news_events_v1.pipeline import read_snapshot

    news, _ = read_snapshot(ROOT / "data/news-snapshot/news.jsonl")
    examples = json.loads(args.labels.read_text(encoding="utf-8"))["examples"]
    reports = []
    for name in args.names:
        corpus = open_corpus(name)
        report = quality(corpus, examples)
        report["inventory"] = inventory(corpus, news)
        if args.matching:
            report["matching"] = matching(
                corpus,
                news,
                load_profiles(
                    ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl"
                ),
            )
        write_json(corpus.path / "report.json", report)
        reports.append(report)
    write_json(args.output, reports)
    print(
        json.dumps(
            [
                {
                    k: r[k]
                    for k in (
                        "name",
                        "groups",
                        "tokens",
                        "reported_cost",
                        "latency_seconds",
                    )
                }
                for r in reports
            ],
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
