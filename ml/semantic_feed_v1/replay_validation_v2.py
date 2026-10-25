"""Revalidate saved development traces offline without touching any frozen file."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .semantic import fingerprint, write_new
from .semantic_validation_v2 import (
    REGISTRY,
    RULE_VERSION,
    VALIDATION_VERSION,
    revalidate_trace,
)


def compare_saved(cache, labels, *, development_pairs):
    rows = []
    for path in sorted(Path(cache).glob("*.json")):
        trace = json.loads(path.read_text(encoding="utf-8"))
        context = trace["identity"]["context"]
        if context["pair_id"] not in development_pairs:
            continue
        before = path.read_bytes()
        overlay = revalidate_trace(trace)
        raw = json.loads(trace["raw_response"])
        after = overlay["result"]
        rows.append(
            {
                "case_id": labels[context["pair_id"]],
                "pair_id": context["pair_id"],
                "company_id": context["company_id"],
                "event_id": context["event_id"],
                "reasoning_effort": trace["identity"]["request"].get(
                    "reasoning_effort"
                ),
                "cache_key": trace["cache_key"],
                "source_file": str(path),
                "source_file_sha256": hashlib.sha256(before).hexdigest(),
                "raw_fingerprint": trace["raw_fingerprint"],
                "context_fingerprint": fingerprint(context),
                "raw_decision": raw["decision"],
                "frozen_decision": (trace["result"] or {}).get("decision"),
                "frozen_error": trace["error"],
                "v2_decision": (after or {}).get("decision"),
                "v2_error": overlay["error"],
                "changed": trace["result"] != after,
                "overlay": overlay,
            }
        )
        if path.read_bytes() != before:
            raise ValueError("source_trace_changed_during_replay")
    groups = {}
    for mode in sorted({r["reasoning_effort"] for r in rows}):
        selected = [r for r in rows if r["reasoning_effort"] == mode]
        groups[mode] = {
            "traces": len(selected),
            "frozen_validated": sum(r["frozen_decision"] is not None for r in selected),
            "v2_validated": sum(r["v2_decision"] is not None for r in selected),
            "frozen_supported": sum(
                r["frozen_decision"] in ("direct", "supported_conditional")
                for r in selected
            ),
            "v2_supported": sum(
                r["v2_decision"] in ("direct", "supported_conditional")
                for r in selected
            ),
            "v2_errors": dict(
                Counter(r["v2_error"] for r in selected if r["v2_error"])
            ),
            "changed_case_ids": sorted(r["case_id"] for r in selected if r["changed"]),
        }
    return {
        "version": "semantic-validation-comparison/2",
        "validation_version": VALIDATION_VERSION,
        "rule_version": RULE_VERSION,
        "premise_registry_fingerprint": fingerprint(REGISTRY),
        "scope": "Development24 low/high only; same paid raw responses, offline replay, no new model requests.",
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
        "quality_interpretation": "Recovery of a narrow conditional planning channel is not verified impact, human gold, precision/recall, or production readiness. Repeated MROT announcements are one economic topic. The v2 conservative rule is derived from these development cases, so their recovery is regression evidence, not independent evaluation.",
        "limitations": [
            "Exact reviewed premise wordings only; new wording fails closed pending review.",
            "Recovery only for Russian minimum-wage/employer channel; frozen v1 successes remain unchanged with their existing semantic limitations.",
            "Registered Moscow/St Petersburg jurisdiction is an observed proxy, not operating geography.",
            "Positive workforce ranges do not establish current staff or salary distribution.",
            "Source snapshots contain title/lead, not full article evidence.",
        ],
        "reasoning_modes": groups,
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cache",
        type=Path,
        default=Path("ml/.scratch/semantic-feed/continuation-20261024/cache"),
    )
    parser.add_argument(
        "--development-manifest",
        type=Path,
        default=Path(
            "ml/.scratch/semantic-feed/continuation-20261024/development-low/manifest.json"
        ),
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    labels = json.loads(
        Path(__file__)
        .with_name("reports")
        .joinpath("review-diagnostics.json")
        .read_text(encoding="utf-8")
    )["pairs"]
    labels = {r["company_id"] + ":" + r["event_id"]: r["case_id"] for r in labels}
    selected = set(
        json.loads(args.development_manifest.read_text(encoding="utf-8"))[
            "selected_pair_ids"
        ]
    )
    result = compare_saved(args.cache, labels, development_pairs=selected)
    expected = {(pair, mode) for pair in selected for mode in ("low", "high")}
    actual = {(r["pair_id"], r["reasoning_effort"]) for r in result["rows"]}
    if expected != actual or len(result["rows"]) != len(expected):
        raise ValueError("development_trace_matrix_incomplete_or_duplicated")
    write_new(args.output, result)
    print(json.dumps(result["reasoning_modes"], ensure_ascii=False))


if __name__ == "__main__":
    main()
