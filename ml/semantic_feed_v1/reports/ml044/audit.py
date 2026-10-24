"""Read-only restoration and paid-evidence audit; never imports a live dispatcher.

Run from repository root: python -m ml.semantic_feed_v1.reports.ml044.audit
Outputs are new files (exclusive creation); inputs and historical reports stay intact.
"""

import argparse
import gzip
import hashlib
import json
import sqlite3
from collections import Counter
from pathlib import Path

from ml.company_event_matching_v1.evaluate_quality import load
from ml.event_corpus_v1.corpus import digest
from ml.semantic_feed_v1.discovery import discover
from ml.semantic_feed_v1.reports.continuation.evaluate_results import (
    summarize,
    summarize_attempts,
)
from ml.semantic_feed_v1.semantic import PROMPT, Decision, fingerprint, validate_result

ROOT = Path(__file__).resolve().parents[4]
REPORTS = ROOT / "ml/semantic_feed_v1/reports"
CONTINUATION = ROOT / "ml/.scratch/semantic-feed/continuation-20261024"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def relative(path):
    return path.relative_to(ROOT).as_posix()


def restored_path(value):
    """Windows relative artifact references are portable data, not local filenames."""
    path = (ROOT / value.replace("\\", "/")).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("artifact path escapes repository")
    return path


def inventory(paths):
    return {relative(path): sha(path) for path in sorted(set(paths))}


def audit():
    snapshot = ROOT / "data/news-snapshot/news.jsonl"
    profiles = ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl"
    corpus = ROOT / "ml/.scratch/event-corpus/snapshot-glm/records.jsonl"
    news = [json.loads(s) for s in snapshot.read_text(encoding="utf-8").splitlines()]
    companies = [
        json.loads(s) for s in profiles.read_text(encoding="utf-8").splitlines()
    ]
    records = [json.loads(s) for s in corpus.read_text(encoding="utf-8").splitlines()]
    historic = read(REPORTS / "input-manifest.json")
    historical_files = {
        path: {"expected": expected, "actual": sha(restored_path(path))}
        for path, expected in historic["files"].items()
    }
    for name, item in historical_files.items():
        data = restored_path(name).read_bytes()
        crlf = data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        item["historical_crlf_equivalent"] = (
            hashlib.sha256(crlf).hexdigest() == item["expected"]
        )
    raw_paths, raw_errors = [], []
    for row in records:
        if not row.get("raw_response_path"):
            continue
        path = restored_path(row["raw_response_path"])
        if not path.is_file():
            raw_errors.append({"news_id": row["news_id"], "reason": "missing raw"})
            continue
        raw_paths.append(path)
        if digest(read(path).get("response")) != row["raw_response_fingerprint"]:
            raw_errors.append(
                {"news_id": row["news_id"], "reason": "raw hash mismatch"}
            )
    caches = sorted((CONTINUATION / "cache").glob("*.json"))
    traces = [read(path) for path in caches]
    cache_errors = []
    for path, trace in zip(caches, traces, strict=True):
        if (
            path.stem != trace["cache_key"]
            or fingerprint(trace["identity"]) != path.stem
        ):
            cache_errors.append({"cache_key": path.stem, "reason": "identity hash"})
        if fingerprint(trace["raw_response"]) != trace["raw_fingerprint"]:
            cache_errors.append({"cache_key": path.stem, "reason": "raw hash"})
    result_paths = sorted(CONTINUATION.glob("*/attempt-*-result.json"))
    reservation_paths = sorted(CONTINUATION.glob("*/attempt-*-reservation.json"))
    attempts, reservations = (
        [read(p) for p in result_paths],
        [read(p) for p in reservation_paths],
    )
    attempts_by_id = {row["attempt_id"]: row for row in attempts}
    physical_links = []
    for row in attempts:
        matched = [
            trace
            for trace in traces
            if trace["identity"]["request"] == row["request"]
            and trace["raw_response"] == row["response"]
            and trace["context"]["pair_id"] == row["pair_id"]
        ]
        if len(matched) != 1:
            physical_links.append(
                {"attempt_id": row["attempt_id"], "cache_matches": len(matched)}
            )
    ledger_path = ROOT / "ml/.scratch/ml-quality-research/ledger.sqlite3"
    # Immutable prevents SQLite from creating journal/shared-memory files during audit.
    with sqlite3.connect(
        f"file:{ledger_path}?mode=ro&immutable=1", uri=True
    ) as connection:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        ledger_rows = connection.execute(
            "SELECT id,run_id,case_id,status FROM attempts ORDER BY id"
        ).fetchall()
    ledger_by_id = {row[0]: row for row in ledger_rows}
    ledger_errors = []
    for attempt_id, result in attempts_by_id.items():
        ledger = ledger_by_id.get(attempt_id)
        if ledger is None or ledger[2:] != (result["pair_id"], result["status"]):
            ledger_errors.append(attempt_id)
    loaded_news, events, loaded_profiles = load()
    discovered = [
        pair
        for profile in loaded_profiles
        for pair in discover(profile, events, loaded_news)
    ]
    company_by_id = {p["company_id"]: p for p in loaded_profiles}
    event_by_id = {e.news_id: e for e in events}
    context_hash_errors = []
    for trace in traces:
        context = trace["context"]
        if context["profile_fingerprint"] != fingerprint(
            company_by_id[context["company_id"]]
        ):
            context_hash_errors.append(
                {"cache_key": trace["cache_key"], "reason": "profile fingerprint"}
            )
        if context["event_fingerprint"] != fingerprint(
            event_by_id[context["event_id"]].model_dump()
        ):
            context_hash_errors.append(
                {"cache_key": trace["cache_key"], "reason": "event fingerprint"}
            )
    frozen_holdout = read(REPORTS / "frozen-holdout.json")
    holdout_manifest = read(CONTINUATION / "holdout/manifest.json")
    holdout_keys = {r["cache_key"] for r in holdout_manifest["results"]}
    holdout_traces = [t for t in traces if t["cache_key"] in holdout_keys]
    development = [t for t in traces if t["cache_key"] not in holdout_keys]
    labels = read(REPORTS / "review-diagnostics.json")["pairs"]
    holdout_details = []
    for trace in holdout_traces:
        raw = json.loads(trace["raw_response"])
        error = None
        try:
            validated = validate_result(trace["raw_response"], trace["context"])
            if validated != trace["result"]:
                cache_errors.append(
                    {"cache_key": trace["cache_key"], "reason": "saved result mismatch"}
                )
        except ValueError as exc:
            error = str(exc)
            if trace["result"] is not None:
                cache_errors.append(
                    {
                        "cache_key": trace["cache_key"],
                        "reason": "invalid saved acceptance",
                    }
                )
        holdout_details.append(
            {
                "pair_id": trace["context"]["pair_id"],
                "cache_key": trace["cache_key"],
                "raw_decision": raw["decision"],
                "validated_decision": (trace["result"] or {}).get(
                    "decision", "verification_unavailable"
                ),
                "validation_error": error,
                "economic_bridge": raw["economic_bridge"],
                "missing_evidence": raw["missing_evidence"],
                "unsupported_premises": raw["unsupported_premises"],
                "source_urls": sorted(
                    {r["url"] for r in trace["context"]["source_excerpts"]}
                ),
            }
        )
    decisions_path = ROOT / "ml/.scratch/ml042/decisions.jsonl.gz"
    with gzip.open(decisions_path, "rt", encoding="utf-8") as handle:
        economic_rows = [json.loads(line) for line in handle]
    freeze = read(CONTINUATION / "freeze.json")
    protected = [
        snapshot,
        profiles,
        corpus,
        ledger_path,
        decisions_path,
        *raw_paths,
        *caches,
        *result_paths,
        *reservation_paths,
        CONTINUATION / "freeze.json",
    ]
    protected += sorted(CONTINUATION.glob("*/manifest.json"))
    result = {
        "version": "ml044-restoration-audit/1",
        "live_calls": 0,
        "scope": "Read-only byte/content hashes and offline original-validator replay. No source fetch, inference, paid retry or benchmark rewrite.",
        "inputs": {
            "news": len(news),
            "unique_news_ids": len({r["id"] for r in news}),
            "profiles": len(companies),
            "unique_company_ids": len({r["company_id"] for r in companies}),
            "corpus_rows": len(records),
            "events": sum(len(r["events"]) for r in records),
            "statuses": dict(Counter(r["status"] for r in records)),
            "title_only_news": sum(not r.get("lead") for r in news),
            "historical_hashes": historical_files,
            "historical_hash_mismatches": [
                k for k, v in historical_files.items() if v["expected"] != v["actual"]
            ],
            "referenced_raw_rows": len(raw_paths),
            "unique_raw_files": len(set(raw_paths)),
            "raw_errors": raw_errors,
        },
        "discovery_replay": {
            "version": "discovery/1",
            "pairs": len(discovered),
            "unique_events": len({p["event_id"] for p in discovered}),
            "event_types": dict(Counter(p["event_type"] for p in discovered)),
        },
        "economic_saved_replay": {
            "rows": len(economic_rows),
            "accepted": sum(r["decision"]["accepted"] for r in economic_rows),
            "baseline_accepted": sum(r["baseline_accepted"] for r in economic_rows),
            "levels": dict(Counter(r["decision"]["level"] for r in economic_rows)),
        },
        "cache": {
            "entries": len(traces),
            "integrity_errors": cache_errors,
            "physical_cache_link_errors": physical_links,
            "current_input_context_hash_errors": context_hash_errors,
            "offline_replay_hits": len(traces),
            "offline_replay_misses": 0,
            "interpretation": "All existing continuation entries loaded locally; no dispatch was attempted. Not a count of historical UI cache hits.",
        },
        "ledger": {
            "integrity_check": integrity,
            "total_physical_attempts": len(ledger_rows),
            "statuses": dict(Counter(r[3] for r in ledger_rows)),
            "unknown_spent_ids": [r[0] for r in ledger_rows if r[3] == "unknown_spent"],
            "continuation_ids": sorted(attempts_by_id),
            "continuation_link_errors": ledger_errors,
        },
        "continuation_telemetry": summarize_attempts(attempts, reservations),
        "development_telemetry": summarize_attempts(
            [r for r in attempts if r["attempt_id"] < 1571]
        ),
        "holdout_telemetry": summarize_attempts(
            [r for r in attempts if r["attempt_id"] >= 1571]
        ),
        "development": summarize(development, labels),
        "holdout": {
            "state": holdout_manifest["state"],
            "already_executed": True,
            "physical_attempt_ids": sorted(
                r["attempt_id"] for r in attempts if r["attempt_id"] >= 1571
            ),
            "frozen_pair_ids_match": set(holdout_manifest["selected_pair_ids"])
            == {r["pair_id"] for r in frozen_holdout["pairs"]},
            "freeze_matches": holdout_manifest["freeze"] == freeze,
            "original_prompt_fingerprint_matches": fingerprint(PROMPT)
            == freeze["prompt"],
            "original_schema_fingerprint_matches": fingerprint(
                Decision.model_json_schema()
            )
            == freeze["schema"],
            "saved_semantic_code_text_fingerprint": freeze["semantic_code"],
            "original_semantic_code_fingerprint_matches": fingerprint(
                (ROOT / "ml/semantic_feed_v1/semantic.py").read_text(encoding="utf-8")
            )
            == freeze["semantic_code"],
            "independent_human": False,
            "limitation": "Frozen pre-dispatch artifact and exact saved identities support reproducibility, not independent human gold or proof of no prior model exposure. All holdout outputs are now observed; validator-v2 replay is post-hoc development.",
            "raw_decisions": dict(Counter(r["raw_decision"] for r in holdout_details)),
            "validated_decisions": dict(
                Counter(r["validated_decision"] for r in holdout_details)
            ),
            "pairs": sorted(holdout_details, key=lambda r: r["pair_id"]),
        },
        "protected_file_sha256": inventory(protected),
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("restoration-audit.json"),
    )
    args = parser.parse_args()
    result = audit()
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(
        json.dumps(
            {
                "output": str(args.output),
                "inputs": result["inputs"],
                "cache": result["cache"],
                "holdout": result["holdout"]["validated_decisions"],
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
