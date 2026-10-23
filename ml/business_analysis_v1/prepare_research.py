"""Freeze diverse offline contexts/requests; deliberately has no network sender."""

import hashlib
import json
import subprocess
from pathlib import Path

from ml.company_event_matching_v1.matching import load_profiles, rank
from ml.news_events_v1.pipeline import baseline, read_snapshot, write_json

from .engine import ANALYZE, CRITIC, MODEL, PROMPT_VERSION, build_context, request
from .research_ledger import Ledger


def main():
    common = Path(
        subprocess.check_output(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            text=True,
        ).strip()
    )
    storage = common.parent / "ml/.scratch/ml-quality-research"
    ledger = Ledger(storage / "ledger.sqlite3")
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    roles = ["cfo", "ceo", "treasurer", "owner", "chief_accountant"]
    selected = []
    used_news, used_companies = set(), set()
    kinds = [
        "key_rate",
        "labour_market",
        "currency",
        "sanctions",
        "logistics",
        "regulation",
        "inflation",
        "commodity_prices",
        "consumer_demand",
        "corporate",
        "other",
        "unknown",
    ]
    for kind in kinds:
        for item in news:
            if item.id in used_news:
                continue
            event = baseline(item)
            if event.event_type != kind:
                continue
            options = [p for p in profiles if p["company_id"] not in used_companies]
            if not options:
                break
            matches = [(p, rank(p, [event], {item.id: item})) for p in options]
            profile, cards = next(((p, c) for p, c in matches if c), matches[0])
            role = roles[len(selected) % len(roles)]
            context = build_context(
                item, event, cards[0] if cards else None, profile, role
            )
            selected.append(
                {
                    "case_id": f"quality-{len(selected) + 1:02}",
                    "context": context.model_dump(),
                    "analyst_request": request("analysis", context),
                    "event_status": event.status,
                    "assertion_status": event.assertion_status,
                    "expected": {
                        "preserve_modality": True,
                        "preserve_gaps": True,
                        "abstain_without_match": not bool(cards),
                    },
                    "evaluation": {
                        key: None
                        for key in (
                            "factual_errors",
                            "personalization",
                            "causal_mechanism",
                            "unsupported_claims",
                            "critic_findings",
                            "missed_errors",
                        )
                    },
                    "event_origin": "offline_baseline_not_semantic_gold",
                }
            )
            used_news.add(item.id)
            used_companies.add(profile["company_id"])
            break
    bundle = {
        "model": MODEL,
        "prompt_version": PROMPT_VERSION,
        "prompts_sha256": hashlib.sha256(
            (ANALYZE + "\n" + CRITIC).encode()
        ).hexdigest(),
        "cases": selected,
        "bank_context": "unavailable",
        "label_status": "implementer expectations; human adjudication pending",
    }
    frozen = storage / "frozen-cases-v1.json"
    if frozen.exists() and json.loads(frozen.read_text(encoding="utf-8")) != bundle:
        raise ValueError(
            "frozen cases differ; document a new version instead of overwriting"
        )
    write_json(frozen, bundle)
    summary = {
        "case_count": len(selected),
        "unique_news": len(used_news),
        "unique_companies": len(used_companies),
        "roles": sorted({c["context"]["role"] for c in selected}),
        "types": [c["context"]["event_type"] for c in selected],
        "prompts_sha256": bundle["prompts_sha256"],
        "budget": ledger.balance(),
        "live_status": "blocked_monetary_control_unverified",
        "reason": "No verified pricing or current shared organizer daily remaining budget; no dispatch.",
        "physical_calls": 0,
        "cost_rub": 0,
        "trace": "ml/.scratch/ml-quality-research/frozen-cases-v1.json",
    }
    smoke = storage / "smoke-summary.json"
    if smoke.exists():
        summary["live_smoke"] = json.loads(smoke.read_text(encoding="utf-8"))
        summary["live_status"] = "stopped_after_smoke_transport_error"
        summary["reason"] = (
            "User approved two unknown-cost requests; first failed transport; no automatic retry or Critic dispatch."
        )
        summary["physical_calls"] = ledger.balance()["used"]
        summary["cost_rub"] = None
    write_json(Path("ml/business_analysis_v1/research-summary.json"), summary)
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
