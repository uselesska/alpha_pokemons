"""Offline aggregation of saved semantic traces; diagnostics are AI-assisted only."""

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ml.semantic_feed_v1.evaluate import ACCEPTED, REPORTS, compare
from ml.semantic_feed_v1.semantic import fingerprint, validate_result


def raw_decision(trace):
    try:
        value = json.loads(trace["raw_response"]).get("decision", "missing_decision")
        return value if isinstance(value, str) else "invalid_decision"
    except (ValueError, AttributeError):
        return "invalid_json_object"


def summarize_attempts(records, reservations=()):
    """Reported usage costs and shared balance movement are separate observations."""
    by_id = {}
    for record in records:
        attempt_id = record["attempt_id"]
        if attempt_id in by_id and by_id[attempt_id] != record:
            raise ValueError("conflicting attempt records")
        by_id[attempt_id] = record
    groups = defaultdict(list)
    for record in by_id.values():
        groups[record["request"].get("reasoning_effort", "unspecified")].append(record)
    modes = {}
    for mode, rows in groups.items():
        totals = Counter()
        missing = Counter()
        for row in rows:
            usage = row.get("usage") or {}
            values = {
                k: usage.get(k)
                for k in ("prompt_tokens", "completion_tokens", "total_tokens", "cost")
            }
            values["reasoning_tokens"] = (
                usage.get("completion_tokens_details") or {}
            ).get("reasoning_tokens")
            values["latency_seconds"] = row.get("latency_seconds")
            for key, value in values.items():
                if type(value) in (int, float) and math.isfinite(value) and value >= 0:
                    totals[key] += value
                else:
                    missing[key] += 1
        modes[mode] = {
            "physical_result_records": len(rows),
            "reported_totals": dict(totals),
            "missing_telemetry_counts": dict(missing),
            "finish_reasons": dict(Counter(r.get("finish_reason") for r in rows)),
            "statuses": dict(Counter(r["status"] for r in rows)),
            "requests_with_max_tokens": sum("max_tokens" in r["request"] for r in rows),
            "responses_with_reasoning_content": sum(
                bool(
                    ((r.get("raw_api_response") or {}).get("choices") or [{}])[0]
                    .get("message", {})
                    .get("reasoning_content")
                )
                for r in rows
            ),
        }
    snapshots = [
        r[k]
        for r in by_id.values()
        for k in ("gateway_budget_before", "gateway_budget_after")
        if r.get(k)
    ]
    snapshots.sort(key=lambda r: r["timestamp"])
    budget = {"observation_count": len(snapshots)}
    if snapshots:
        first, last = snapshots[0], snapshots[-1]
        same_reset = first["budget_reset_at"] == last["budget_reset_at"]
        budget.update(
            {
                "first": first,
                "last": last,
                "same_reset": same_reset,
                "observed_shared_spend_delta": last["spend"] - first["spend"]
                if same_reset
                else None,
            }
        )
    return {
        "cost_interpretation": "Sum of API usage.cost in undisclosed Gateway units; shared spend delta can include other users and delayed billing. Neither is an independently reconciled monetary cost.",
        "result_records": len(by_id),
        "reserved_attempt_ids_without_result": sorted(
            {r["attempt_id"] for r in reservations} - by_id.keys()
        ),
        "reasoning_modes": modes,
        "shared_gateway_budget_observations": budget,
    }


def summarize(traces, labels):
    groups = defaultdict(list)
    for trace in traces:
        identity = trace["identity"]
        context = identity["context"]
        if trace.get("context", context) != context:
            raise ValueError("trace context mismatch")
        if trace.get("raw_fingerprint") != fingerprint(trace["raw_response"]):
            raise ValueError("raw fingerprint mismatch")
        if (
            trace.get("result") is not None
            and validate_result(trace["raw_response"], context) != trace["result"]
        ):
            raise ValueError("saved result mismatch")
        groups[identity["request"].get("reasoning_effort", "unspecified")].append(trace)
    modes = {}
    for mode, rows in groups.items():
        predictions = {}
        raw_decisions = Counter()
        validation_failures = []
        for row in rows:
            context = row["identity"]["context"]
            raw_decisions[raw_decision(row)] += 1
            if row.get("result") is None:
                try:
                    validate_result(row["raw_response"], context)
                except ValueError as exc:
                    validation_failures.append(
                        {"pair_id": context["pair_id"], "reason": str(exc)}
                    )
            key = context["event_id"], context["company_id"]
            value = (row.get("result") or {}).get(
                "decision", "verification_unavailable"
            )
            if key in predictions and predictions[key] != value:
                raise ValueError(
                    "conflicting repeated decision; evaluate runs separately"
                )
            predictions[key] = value
        selected = [
            r for r in labels if (r["event_id"], r["company_id"]) in predictions
        ]
        companies = {}
        for uid in ("U_27148", "U_19717", "U_111822"):
            company_rows = [
                r for r in rows if r["identity"]["context"]["company_id"] == uid
            ]
            accepted = [
                r
                for r in company_rows
                if (r.get("result") or {}).get("decision") in ACCEPTED
            ]
            companies[uid] = {
                "assessed_pairs": len(
                    {
                        r["identity"]["context"]["pair_id"]
                        for r in company_rows
                        if r.get("result")
                    }
                ),
                "accepted_pairs": sorted(
                    {r["identity"]["context"]["pair_id"] for r in accepted}
                ),
                "accepted_event_types": sorted(
                    {r["identity"]["context"]["event_type"] for r in accepted}
                ),
            }
        modes[mode] = {
            "saved_traces": len(rows),
            "unique_pairs": len(predictions),
            "raw_model_decisions_unvalidated": dict(raw_decisions),
            "validation_failures": validation_failures,
            "decisions": dict(
                Counter(
                    (r.get("result") or {}).get("decision", "verification_unavailable")
                    for r in rows
                )
            ),
            "diagnostic_comparison": compare(selected, predictions),
            "three_companies": companies,
        }
    matched = defaultdict(dict)
    for mode, rows in groups.items():
        for row in rows:
            identity = row["identity"]
            body = dict(identity["request"])
            body.pop("reasoning_effort", None)
            # Equal contexts alone are insufficient: every other generation setting must match.
            key = fingerprint({**identity, "request": body})
            matched[key][mode] = row
    paired = []
    for key, variants in matched.items():
        if "low" in variants and "high" in variants:
            paired.append(
                {
                    "matched_input_sha256": key,
                    "pair_id": variants["low"]["identity"]["context"]["pair_id"],
                    "low_raw_unvalidated": raw_decision(variants["low"]),
                    "high_raw_unvalidated": raw_decision(variants["high"]),
                    "low": (variants["low"].get("result") or {}).get(
                        "decision", "verification_unavailable"
                    ),
                    "high": (variants["high"].get("result") or {}).get(
                        "decision", "verification_unavailable"
                    ),
                }
            )
    return {
        "independent_human": False,
        "interpretation": "AI-assisted diagnostic comparisons, not human gold or precision/recall; economic bridge audit is separate",
        "reasoning_modes": modes,
        "matched_low_high": paired,
        "matched_low_high_count": len(paired),
        "matched_decision_changes": sum(r["low"] != r["high"] for r in paired),
        "matched_raw_decision_changes": sum(
            r["low_raw_unvalidated"] != r["high_raw_unvalidated"] for r in paired
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "cache_dirs",
        type=Path,
        nargs="+",
        help="Explicit saved cache directories; no network access",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--run-storage",
        type=Path,
        help="Optional run storage containing stage attempt records",
    )
    args = parser.parse_args()
    traces = [
        json.loads(p.read_text(encoding="utf-8"))
        for folder in args.cache_dirs
        for p in sorted(folder.glob("*.json"))
    ]
    labels = json.loads(
        (REPORTS / "review-diagnostics.json").read_text(encoding="utf-8")
    )["pairs"]
    summary = summarize(traces, labels)
    if args.run_storage:
        records = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(args.run_storage.glob("*/attempt-*-result.json"))
        ]
        reservations = [
            json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(args.run_storage.glob("*/attempt-*-reservation.json"))
        ]
        summary["attempt_telemetry"] = summarize_attempts(records, reservations)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
