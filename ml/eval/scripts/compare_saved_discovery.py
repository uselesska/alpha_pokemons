"""Offline comparison on saved real extraction; never dispatches an LLM request.

The old fulltext corpus is NOT the current night corpus. Translate fields explicitly,
retain original source offsets and report rejected inputs instead of repairing them.
Company/article shortlist and event-only hypotheses are different units, not P@5.
"""

import argparse
import hashlib
import json
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ml.event_impact_v1.contracts import CorpusEvent, fingerprint
from ml.event_impact_v1.discovery import discover as event_discover
from ml.fulltext_recommendations import discover as main_discover
from ml.fulltext_recommendations.contracts import News
from ml.semantic_feed_v1.discovery import SUBJECTS


def translate(record, event):
    facts = [
        {k: f[k] for k in ("field", "start", "end", "quote")} for f in event["facts"]
    ]
    return CorpusEvent.model_validate(
        {
            "event_id": event["event_id"],
            "event_version": 1,
            "payload": {
                "category": event["event_type"],
                "subject": event["subject"],
                "modality": event["assertion_status"],
                "event_date_text": None,
                "facts": facts,
                "uncertainty": event["information_gaps"],
            },
            "source_refs": [
                {
                    "news_version_id": record["news_input_version_id"],
                    "input_hash": record["source_version"],
                    "evidence": facts,
                    "source": record["news"],
                }
            ],
        }
    )


def compare(database, run_id, profiles, output):
    output.mkdir(parents=True, exist_ok=False)
    started = time.perf_counter()
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    connection.execute("PRAGMA query_only=ON")
    counts, reasons, channels = Counter(), Counter(), Counter()
    records, eligible, covered_companies = [], [], set()
    source_digest = hashlib.sha256()
    for (raw,) in connection.execute(
        "SELECT record FROM items WHERE run_id=? AND record IS NOT NULL ORDER BY position",
        (run_id,),
    ):
        record = json.loads(raw)
        source_digest.update(raw.encode())
        source_digest.update(b"\n")
        news = News.model_validate(record["news"])
        candidates = []
        for profile in profiles:
            found = main_discover(profile, news, version="fulltext-discovery/2")
            if found:
                candidates.append(profile["company_id"])
                reasons.update(found)
                covered_companies.add(profile["company_id"])
        counts["articles"] += 1
        counts["main_company_article_candidates"] += len(candidates)
        counts["articles_with_main_candidates"] += bool(candidates)
        for original in record.get("events", []):
            counts["saved_events"] += 1
            row = {
                "event_id": original["event_id"],
                "event_type": original["event_type"],
                "title": news.title,
                "url": news.url,
                "main_company_article_candidates": len(candidates),
            }
            try:
                event = translate(record, original)
            except ValidationError as exc:
                counts["stage1_input_rejected"] += 1
                row["input_errors"] = [
                    e["type"] + ":" + ".".join(map(str, e["loc"])) for e in exc.errors()
                ]
            else:
                result = event_discover(event)
                counts["stage1_" + result.status] += 1
                counts["stage1_hypotheses"] += len(result.hypotheses)
                channels.update(h.channel for h in result.hypotheses)
                row["rules"] = result.model_dump(mode="json")
                if result.status != "needs_review":
                    eligible.append((original["event_type"], event, row))
            records.append(row)
    connection.close()
    # Freeze five distinct event families BEFORE seeing model responses.
    selected = []
    for family in (
        "key_rate",
        "logistics",
        "regulation",
        "commodity_prices",
        "corporate",
    ):
        match = next((x for x in eligible if x[0] == family), None)
        if match:
            selected.append(match)
    patterns = {**SUBJECTS, "fish": r"\b(?:рыб\w*|fish\w*)"}
    summary = {
        "schema_version": "saved-discovery-comparison/1",
        "run_id": run_id,
        "source_kind": "historical_saved_real_model_outputs_not_current_night_corpus",
        "saved_run_records_sha256": source_digest.hexdigest(),
        "profiles_fingerprint": fingerprint(profiles),
        "main_version": "fulltext-discovery/2",
        "profiles": len(profiles),
        "profiles_without_industry_lexical_family": sum(
            not any(
                re.search(p, x["raw"]["MAINOKVED_NAME"], re.IGNORECASE)
                for p in patterns.values()
            )
            for x in profiles
        ),
        "companies_with_any_main_candidate": len(covered_companies),
        "counts": dict(counts),
        "main_reasons": dict(reasons),
        "stage1_channels": dict(channels),
        "llm_requests": 0,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
        "quality_verified": False,
        "limitations": [
            "Candidate counts and hypotheses have different units; not a quality ranking.",
            "Saved extraction can be wrong; no independent labels or blind holdout.",
            "No Semantic/Analyst rerun, product latency or monetary cost measurement.",
            "Old fulltext fields translated explicitly; rejected inputs retained in denominator.",
            "One non-random event per family is a diagnostic pilot, not population accuracy.",
        ],
        "pilot_ids": [event.event_id for _, event, _ in selected],
    }
    for name, value in [
        ("summary.json", summary),
        ("results.private.json", records),
        ("pilot-inputs.private.json", [e.model_dump() for _, e, _ in selected]),
    ]:
        (output / name).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--run-id", default="corpus-ml063a-final")
    parser.add_argument(
        "--profiles",
        type=Path,
        default=Path("ml/company_profiles_v1/results/company_profiles.jsonl"),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    profiles = [
        json.loads(s) for s in args.profiles.read_text().splitlines() if s.strip()
    ]
    print(
        json.dumps(
            compare(args.database, args.run_id, profiles, args.output),
            ensure_ascii=False,
            indent=2,
        )
    )
