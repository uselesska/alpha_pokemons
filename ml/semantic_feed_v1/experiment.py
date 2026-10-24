"""Explicit sequential frozen-pair experiment; no retries or automatic reset resume."""

import argparse
import json
import os
from collections import Counter
from pathlib import Path

import httpx

from ml.company_event_matching_v1.evaluate_quality import load
from ml.news_events_v1.pipeline import write_json
from ml.workflow_inspector_v1.inspector import load_key

from .discovery import discover
from .runner import ControlledRunner
from .semantic import (
    PROMPT,
    Decision,
    build_context,
    fingerprint,
    review,
    write_new,
)

ROOT = Path(__file__).resolve().parents[2]
REPORTS = Path(__file__).with_name("reports")
STORAGE = ROOT / "ml/.scratch/semantic-feed/continuation-20261024"


def inputs():
    news, events, profiles = load()
    return news, {e.news_id: e for e in events}, {p["company_id"]: p for p in profiles}


def prepare():
    """Freeze implementation before opening holdout; never overwrite a frozen bundle."""
    STORAGE.mkdir(parents=True, exist_ok=True)
    frozen = {
        "prompt": fingerprint(PROMPT),
        "schema": fingerprint(Decision.model_json_schema()),
        "semantic_code": fingerprint(
            Path(__file__).with_name("semantic.py").read_text(encoding="utf-8")
        ),
        "reasoning_settings": ["low", "high"],
        "max_tokens": None,
        "authorization": "explicit user continuation: sequential unknown-price pilot; >70 admission only",
        "concurrency": 1,
        "independent_human": False,
    }
    freeze_path = STORAGE / "freeze.json"
    if freeze_path.exists():
        if json.loads(freeze_path.read_text(encoding="utf-8")) != frozen:
            raise ValueError("experiment freeze changed")
    else:
        write_new(freeze_path, frozen)
    news, events, profiles = inputs()
    dev = json.loads((REPORTS / "semantic-freeze.json").read_text(encoding="utf-8"))[
        "paired_benchmark_pair_ids"
    ]
    holdout = json.loads((REPORTS / "frozen-holdout.json").read_text(encoding="utf-8"))[
        "pairs"
    ]
    bundle = {"freeze": frozen, "development": [], "holdout": []}
    for group, ids in (
        ("development", dev),
        ("holdout", [p["pair_id"] for p in holdout]),
    ):
        for pid in ids:
            uid, nid = pid.split(":", 1)
            profile, event = profiles[uid], events[nid]
            found = discover(profile, [event], news)
            discovery = (
                found[0]
                if found
                else {
                    "pair_id": pid,
                    "company_id": uid,
                    "news_id": nid,
                    "event_id": nid,
                    "discovery_version": "discovery/1",
                    "reasons": [
                        "frozen evaluation control; not recovered by Discovery"
                    ],
                }
            )
            context = build_context(profile, event, news[nid], discovery)
            bundle[group].append(
                {"pair_id": pid, "discovery": discovery, "context": context}
            )
    path = STORAGE / "inputs.json"
    if path.exists():
        if json.loads(path.read_text(encoding="utf-8")) != bundle:
            raise ValueError("frozen inputs changed")
    else:
        write_new(path, bundle)
    return bundle


def execute(stage, *, live=False):
    if not live:
        raise ValueError("explicit --live required")
    bundle = prepare()
    selected = bundle["holdout" if stage == "holdout" else "development"]
    effort = "low" if stage == "development-low" else "high"
    if stage == "smoke":
        selected = [selected[i] for i in (0, 3, 12, 7)]
    output = STORAGE / stage
    output.mkdir(exist_ok=True)
    news, events, profiles = inputs()
    load_key()
    observations_path = STORAGE / "contract-observations.json"
    observed = (
        json.loads(observations_path.read_text(encoding="utf-8"))
        if observations_path.exists()
        else {}
    )
    manifest = {
        "stage": stage,
        "state": "running",
        "settings": {"reasoning_effort": effort, "max_tokens": None},
        "selected_pair_ids": [p["pair_id"] for p in selected],
        "results": [],
        "errors": [],
        "freeze": bundle["freeze"],
    }
    reviewed_path = REPORTS / "continuation/smoke-review.json"
    reviewed = (
        json.loads(reviewed_path.read_text(encoding="utf-8"))
        if reviewed_path.exists()
        else {}
    )
    acknowledged = set(reviewed.get("allowed_continue_pair_ids", []))
    manifest["acknowledged_validation_failures"] = sorted(acknowledged)
    with httpx.Client(
        timeout=httpx.Timeout(600, connect=30), follow_redirects=False
    ) as client:
        runner = ControlledRunner(
            client=client,
            key=os.environ["NEWS_EVENTS_API_KEY"],
            ledger=ROOT / "ml/.scratch/ml-quality-research/ledger.sqlite3",
            output=output,
            live=True,
            sequential_pilot=True,
            max_attempts=len(selected),
        )

        def complete(body, pid):
            probe = effort not in observed
            runner.preflight(
                reasoning_effort=effort if probe else None,
                max_tokens=None,
                contract_probe=probe,
            )
            runner.supported_reasoning = tuple(observed)
            raw = runner.complete(body, pid, contract_probe=probe)
            observed.setdefault(
                effort,
                {
                    "status": "Gateway accepted request and returned finish_reason=stop",
                    "max_tokens": "omitted",
                    "reasoning_honored": "not independently observable from acceptance alone",
                },
            )
            write_json(observations_path, observed)
            return raw

        try:
            for item in selected:
                uid, nid = item["pair_id"].split(":", 1)
                trace = review(
                    profiles[uid],
                    events[nid],
                    news[nid],
                    item["discovery"],
                    storage=STORAGE,
                    live=True,
                    complete=complete,
                    reasoning_effort=effort,
                    max_tokens=None,
                )
                manifest["results"].append(
                    {
                        "pair_id": item["pair_id"],
                        "cache_key": trace["cache_key"],
                        "cache_hit": trace["cache_hit"],
                        "result": trace["result"],
                        "error": trace["error"],
                    }
                )
                manifest["usage"] = runner.telemetry()
                write_json(output / "manifest.json", manifest)
                print(
                    json.dumps(
                        {
                            "stage": stage,
                            "completed": len(manifest["results"]),
                            "pair_id": item["pair_id"],
                            "decision": (trace["result"] or {}).get("decision"),
                            "error": trace["error"],
                            "attempts": manifest["usage"]["attempts"],
                            "tokens": manifest["usage"]["total_tokens"],
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                if trace["error"] and item["pair_id"] not in acknowledged:
                    # A groundedness refusal stays unavailable; schema/transport failure stops dispatch.
                    Decision.model_validate_json(trace["raw_response"])
                    manifest.setdefault("guarded_diagnostic_pairs", []).append(
                        item["pair_id"]
                    )
            manifest["state"] = "complete"
        except (ValueError, OSError) as exc:
            manifest["state"] = "stopped"
            manifest["errors"].append(str(exc))
        finally:
            manifest["usage"] = runner.telemetry()
            manifest["decisions"] = dict(
                Counter(
                    (r["result"] or {}).get("decision", "verification_unavailable")
                    for r in manifest["results"]
                )
            )
            write_json(output / "manifest.json", manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=(
            "prepare",
            "replay",
            "smoke",
            "development-low",
            "development-high",
            "holdout",
        ),
    )
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.stage == "prepare":
        result = prepare()
    elif args.stage == "replay":
        bundle = prepare()
        news, events, profiles = inputs()
        count = 0
        for group, effort in (
            ("development", "low"),
            ("development", "high"),
            ("holdout", "high"),
        ):
            for item in bundle[group]:
                uid, nid = item["pair_id"].split(":", 1)
                trace = review(
                    profiles[uid],
                    events[nid],
                    news[nid],
                    item["discovery"],
                    storage=STORAGE,
                    reasoning_effort=effort,
                    max_tokens=None,
                )
                if not trace["cache_hit"]:
                    raise ValueError("offline replay cache miss")
                count += 1
        result = {"replayed": count, "new_inference": 0}
    else:
        result = execute(args.stage, live=args.live)
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k
                not in (
                    "development",
                    "holdout",
                    "results",
                    "usage",
                    "selected_pair_ids",
                )
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
