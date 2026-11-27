"""Run deterministic discovery and build the complete offline stage ledger."""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from ml.eval.discovery_v3.rules import score_event
from ml.fulltext_recommendations.contracts import Event
from ml.semantic_feed_v1.semantic import fingerprint

from .annotation import index, load_lines, write_lines
from .synthetic import load_synthetic_registry
from .telemetry import Stage, Telemetry


def event_payload(record, news):
    p = news["payload"]
    facts = []
    for span in record["evidence"]:
        field, start, end = span["field"], span["start"], span["end"]
        if (
            field not in {"body", "title"}
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start < end <= len(p[field])
            or p[field][start:end] != span["quote"]
        ):
            raise ValueError("synthetic event evidence mismatch")
        facts.append(
            {
                "field": field,
                "quote": span["quote"],
                "assertion_status": record["assertion_status"],
                "start": start,
                "end": end,
            }
        )
    if not facts:
        raise ValueError("synthetic event requires at least one source quote")
    core = Event.model_validate(
        {
            "schema_version": "fulltext-event/1",
            "status": "ok",
            "event_type": record["event_type"],
            "assertion_status": record["assertion_status"],
            "subject": record["subject"],
            "jurisdiction": "unknown",
            "temporal_status": "unknown",
            "facts": [
                {k: f[k] for k in ("field", "quote", "assertion_status")} for f in facts
            ],
            "information_gaps": [],
        }
    ).model_dump()
    core["facts"] = facts
    core["event_id"] = f"{p['id']}:{fingerprint(core)[:16]}"
    return core


def run_discovery_smoke(benchmark, output):
    data = load_synthetic_registry(benchmark / "inputs/synthetic")
    cases = index(
        load_lines(benchmark / "ground_truth/synthetic/events.jsonl"), "gold_event_id"
    )
    observations, stages = [], []
    for key, record in sorted(cases.items()):
        # Stage evaluation receives only the frozen event projection, never link labels.
        news = data["news"][record["news_key"]]
        event = event_payload(record, news)
        for uid, company in sorted(data["companies"].items()):
            pair = f"{key}:{uid}"
            start = datetime.now(UTC)
            tick = perf_counter()
            score = score_event(news["payload"], event, company["runtime_projection"])
            elapsed = (perf_counter() - tick) * 1000
            observations.append(
                {
                    "pair_id": pair,
                    "event_id": event["event_id"],
                    "event_fingerprint": fingerprint(event),
                    "company_id": company["runtime_company_id"],
                    "profile_projection_fingerprint": company[
                        "profile_projection_fingerprint"
                    ],
                    "route": score["route"],
                    "rule_version": score["rule_version"],
                }
            )
            stages.extend(
                [
                    Stage(
                        stage_id=f"discovery:{pair}",
                        input_id=pair,
                        stage="discovery",
                        state="completed",
                        started_at=start,
                        finished_at=datetime.now(UTC),
                        cache_lookup="not_applicable",
                        local_latency_ms=elapsed,
                    ),
                    Stage(
                        stage_id=f"semantic:{pair}",
                        input_id=pair,
                        stage="semantic",
                        state="not_started",
                        reason="offline_smoke_no_model",
                        cache_lookup="not_applicable",
                    ),
                ]
            )
    index(observations, "pair_id")
    ledger = Telemetry(stages=stages, attempts=[], jobs=[], cards=[])
    output.mkdir(parents=True)
    write_lines(output / "discovery_routes.jsonl", observations)
    for name, payload in (
        ("synthetic_registry.json", data),
        ("telemetry.json", ledger.model_dump(mode="json")),
        (
            "summary.json",
            {
                "mode": "synthetic_discovery_stage_smoke",
                "synthetic_news": len(data["news"]),
                "synthetic_profiles": len(data["companies"]),
                "validated_event_spans": len(cases),
                "matrix_rows": len(observations),
                "routes": dict(Counter(x["route"] for x in observations)),
                "quality_metrics": None,
                "telemetry": ledger.summary(),
            },
        ),
    ):
        with (output / name).open("x", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, sort_keys=True, indent=2)
    return len(observations)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(
        f"Offline Discovery smoke: {run_discovery_smoke(args.benchmark, args.output)} event-company pairs"
    )


if __name__ == "__main__":
    main()
