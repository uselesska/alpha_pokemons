"""Reproducible offline review material; handwritten stubs are not gold answers."""

import json
from pathlib import Path

from ml.company_event_matching_v1.matching import rank
from ml.news_events_v1.pipeline import baseline, read_snapshot, write_json

from .engine import MODEL, PROMPT_VERSION, build_context, run
from .test_engine import cases, stub


def main():
    output = Path("ml/business_analysis_v1/fixtures")
    controls = []
    for index, (news, event, profile, card) in enumerate(cases()):
        context = build_context(news, event, card, profile, ("cfo", "ceo")[index])
        draft = stub(context)
        responses = [
            draft.model_dump_json(),
            json.dumps({"findings": [], "decision": "accept_for_review"}),
        ]
        recording = {
            "origin": "handwritten_stub_not_llm_not_gold",
            "model": MODEL,
            "prompt_version": PROMPT_VERSION,
            "context": context.model_dump(),
            "responses": responses,
        }
        write_json(output / f"demo-{index + 1}-responses.json", recording)
        (output / f"demo-{index + 1}-event.jsonl").write_text(
            event.model_dump_json() + "\n", encoding="utf-8"
        )
        replay = iter(responses)
        trace = run(context, lambda request, replay=replay: next(replay))
        trace["response_origin"] = recording["origin"]
        write_json(output / f"demo-{index + 1}-trace.json", trace)
        controls.append(
            {
                "news_id": news.id,
                "company_id": profile["company_id"],
                "role": context.role,
                "category": event.event_type,
                "expected_properties": [
                    "quoted facts",
                    "existing feature refs",
                    "conditional mechanism",
                    "bank unavailable",
                    "never published",
                ],
            }
        )
    news_rows, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    from ml.company_event_matching_v1.matching import load_profiles

    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    predicates = {
        "forecast_or_proposal": lambda e: (
            e.assertion_status in ("forecast", "proposed")
        ),
        "ambiguous": lambda e: e.assertion_status in ("uncertain", "opinion"),
        "incomplete_news": lambda e: e.status != "ok",
    }
    for category, predicate in predicates.items():
        item, event = next(
            (n, baseline(n)) for n in news_rows if predicate(baseline(n))
        )
        controls.append(
            {
                "category": category,
                "news_id": item.id,
                "company_id": profiles[0]["company_id"],
                "expected_properties": [
                    "preserve assertion status",
                    "preserve data gaps",
                    "no unsupported fact",
                ],
            }
        )
    item = news_rows[0]
    event = baseline(item)
    unmatched = next(p for p in profiles if not rank(p, [event], {item.id: item}))
    controls.append(
        {
            "category": "unmatched",
            "news_id": item.id,
            "company_id": unmatched["company_id"],
            "expected_properties": ["insufficient_evidence", "no claim of no risk"],
        }
    )
    controls.append(
        {
            "category": "limited_profile",
            "news_id": item.id,
            "company_id": "U_183405",
            "expected_properties": ["missing payments do not prove no turnover"],
        }
    )
    controls.append(
        {
            "category": "bank_available_test_only",
            "fixture": "test_bank_and_semantic_gate",
            "expected_properties": ["exact quote and page ref", "reject absent quote"],
            "limitation": "synthetic plumbing fixture; no real bank position validated",
        }
    )
    write_json(
        output / "control.json",
        {
            "label_status": "implementer properties for human review, not gold answers",
            "cases": controls,
        },
    )
    write_json(
        output / "evaluation.json",
        {
            "model": MODEL,
            "prompt_version": PROMPT_VERSION,
            "origin": "handwritten_stub",
            "automated_checks": "see pytest; structural/evidence invariants only",
            "human_review": {
                k: None
                for k in [
                    "factual_correctness",
                    "personalization",
                    "causality",
                    "source_quality",
                    "six_question_coverage",
                    "unsupported_claim_count",
                    "abstention_correctness",
                ]
            },
            "model_quality_verified": False,
        },
    )


if __name__ == "__main__":
    main()
