"""Offline comparisons against explicitly AI-assisted diagnostics, never human gold."""

import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORTS = Path(__file__).with_name("reports")
ACCEPTED = {"direct", "supported_conditional", "conditional", "baseline_candidate"}


def compare(rows, predictions):
    """Keep missing/technical results separate from economic rejection."""
    counts = Counter()
    disagreements = []
    for row in rows:
        identity = (row["event_id"], row["company_id"])
        actual = predictions.get(identity)
        if actual is None or actual == "verification_unavailable":
            counts["unassessed"] += 1
            continue
        counts["assessed"] += 1
        expected = row["decision"]
        counts["accepted"] += actual in ACCEPTED
        if (actual in ACCEPTED) != (expected in ACCEPTED):
            kind = (
                "false_acceptance_proxy"
                if actual in ACCEPTED
                else "false_rejection_proxy"
            )
            counts[kind] += 1
            disagreements.append(
                {"case_id": row["case_id"], "expected": expected, "actual": actual}
            )
    return {
        "independent_human": False,
        "interpretation": "AI-assisted diagnostic disagreement counts; NOT measured precision/recall",
        "counts": dict(counts),
        "disagreements": disagreements,
    }


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def offline_comparison(semantic_results=()):
    from ml.company_event_matching_v1.evaluate_quality import load
    from ml.company_event_matching_v1.matching import rank
    from ml.company_event_matching_v1.quality import decide

    labels = json.loads(
        (REPORTS / "review-diagnostics.json").read_text(encoding="utf-8")
    )["pairs"]
    news, events, profiles = load()
    by_event = {e.news_id: e for e in events}
    by_company = {p["company_id"]: p for p in profiles}
    baseline, economic = {}, {}
    for row in labels:
        identity = row["event_id"], row["company_id"]
        event, profile = by_event[identity[0]], by_company[identity[1]]
        baseline[identity] = (
            "baseline_candidate" if rank(profile, [event], news) else "no_match"
        )
        economic[identity] = decide(profile, event, news[event.news_id])["level"]
    semantic = {
        (r["event_id"], r["company_id"]): r["decision"] for r in semantic_results
    }
    return {
        "baseline": compare(labels, baseline),
        "economic/2": compare(labels, economic),
        "semantic/1": compare(labels, semantic),
    }


if __name__ == "__main__":
    print(json.dumps(offline_comparison(), ensure_ascii=False, indent=2))
