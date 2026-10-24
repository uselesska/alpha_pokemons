"""Controlled offline/research operations; never changes production defaults."""

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

from pydantic import ValidationError

from .contracts import DraftV2, SemanticReview, parse_context
from .engine import input_fingerprint, request, run, verify
from .evidence import relevant_context
from .human_review import digest, read
from .live_smoke import ROOT, Live, api_key, smoke_client
from .research_ledger import Ledger

MODEL = "z-ai/glm-5.3-flash"
PLAN = Path(__file__).parent / "fixtures/causal-036.json"
CAUSAL_INSTRUCTION = """
Causal grounding review, version critic/8. Review this Draft, not new business ideas.
For each economic claim check event premise -> relevant company feature -> channel
-> realization conditions -> possible business effect -> remaining unknowns.
Event premise must follow from quoted news and its modality. A reported recovery,
forecast, proposal or expectation is not evidence of a newly changed policy,
enforcement intensity, market level or company outcome. Do not invent such changes.
Company link requires a relevant evidenced feature, not thematic overlap or naming
the company. Geographic, sectoral and cross-market bridges need actual evidence;
several hypothetical intermediate steps do not establish applicability.
An 'if' does not license an unsupported premise. Distinguish confirmed applicability,
conditional applicability (relevant feature, explicit unknown realization conditions),
and weak/unsupported applicability (missing evidenced bridge). No probabilities.
Product flags do not prove active balances, floating rates or financing needs.
A conditional funding channel may still be valid if explicitly conditional on
actual financing/repricing; unknown exposure size alone is not a reason to refuse.
Do not infer competitor advantage without evidence about relative circumstances.
Do not transfer macro numbers to company metrics. Inspect supplied source_numbers:
quote, evidence ID and actual mention must support the annotation, including dates.
For refusals distinguish missing company link from merely unknown effect magnitude.
Do not demand unrelated legacy gaps or bank analytics to justify any conditional channel.
Never add missing evidence, repair the Draft, or suggest new mechanisms as facts.
Use existing findings(code,path,detail) with exact problematic fragment and supplied
evidence IDs; report only actionable defects. Weak/unsupported claims require revise.
No defects: accept_for_review with findings=[]. Acceptance is human-review only.
"""


def critic_request(context, draft, version):
    if version not in (7, 8):
        raise ValueError("Unknown Critic version")
    body = request("critic", context, draft, model=MODEL)
    if version == 8:
        body["messages"][0]["content"] += CAUSAL_INSTRUCTION
    return body


def write_new(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value, output, ensure_ascii=False, indent=2)


def critic_probe(case, version, complete):
    context = parse_context(case["context"])
    draft = DraftV2.model_validate_json(case["raw"])
    body = critic_request(context, draft, version)
    raw = complete(body)
    try:
        review = SemanticReview.model_validate_json(raw).model_dump()
        error = None
    except ValueError as exc:
        review, error = None, type(exc).__name__
    return {
        "case_id": case["id"],
        "version": version,
        "context": case["context"],
        "frozen_draft_raw": case["raw"],
        "request": body,
        "response": raw,
        "semantic_review": review,
        "error_type": error,
        "deterministic_findings": [f.model_dump() for f in verify(context, draft)],
        "diagnostic_only": True,
        "published": False,
    }


def replay(directory):
    manifest = read(directory / "experiment.json")
    records = [read(p) for p in sorted(directory.glob("attempt-*.json"))]
    cases = {c["id"]: c for c in manifest["cases"]}
    count = 0
    for saved_path in sorted(directory.glob("result-*.json")):
        saved = read(saved_path)
        selected = [r for r in records if r["case_id"] == saved["case_id"]]
        responses = iter(selected)
        stops = {f["call_index"]: f for f in saved.get("completion_failures", [])}
        calls = [0]

        def complete(
            body, responses=responses, saved_path=saved_path, stops=stops, calls=calls
        ):
            failure = stops.get(calls[0])
            calls[0] += 1
            if failure:
                assert failure["request"] == body
                if failure["attempt_id"] is not None:
                    attempt = next(responses)
                    assert attempt["attempt_id"] == failure["attempt_id"]
                    assert attempt["request"] == body
                raise ValueError(failure["code"])
            attempt = next(responses)
            assert body == attempt["request"], saved_path.name
            if attempt["status"] != "ok":
                raise ValueError(attempt["status"])
            return attempt["response"]

        case = cases[saved["source_case_id"]]
        try:
            if manifest["phase"] == "critic":
                replayed = critic_probe(case, saved["version"], complete)
                fields = (
                    "request",
                    "response",
                    "semantic_review",
                    "error_type",
                    "deterministic_findings",
                )
            else:
                context = parse_context(case["context"])
                if saved["variant"] == "relevant":
                    context = relevant_context(context)
                replayed = run(context, complete, model=MODEL)
                fields = (
                    "context",
                    "analysis",
                    "critic",
                    "final_draft",
                    "deterministic_findings",
                    "semantic_review",
                    "verification_status",
                )
            for field in fields:
                assert replayed[field] == saved[field], (saved_path.name, field)
        except ValueError as exc:
            assert saved.get("error_type") == type(exc).__name__, saved_path.name
        assert next(responses, None) is None, saved_path.name
        count += 1
    with sqlite3.connect(directory.parent / "ledger.sqlite3") as db:
        ids = [
            r[0]
            for r in db.execute(
                "SELECT id FROM attempts WHERE run_id=?", (directory.name,)
            )
        ]
    assert sorted(ids) == sorted(r["attempt_id"] for r in records)
    assert len(records) == sum(
        len([r for r in records if r["case_id"] == read(p)["case_id"]])
        for p in directory.glob("result-*.json")
    )
    return {
        "run_id": directory.name,
        "outcomes": count,
        "attempts": len(records),
        "ledger_matches": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("critic", "context", "replay"))
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--cases", type=Path, default=PLAN)
    args = parser.parse_args()
    if Path(args.run_id).name != args.run_id or args.run_id in (".", ".."):
        parser.error("run-id must be a directory name")
    output = ROOT / args.run_id
    if args.phase == "replay":
        print(json.dumps(replay(output), indent=2))
        return
    if not args.live:
        parser.error("Live dispatch requires --live")
    plan = read(args.cases)
    cases = plan["critic_cases" if args.phase == "critic" else "context_cases"]
    if args.ids:
        if not set(args.ids) <= {c["id"] for c in cases}:
            parser.error("Unknown case ID")
        cases = [c for c in cases if c["id"] in args.ids]
    output.mkdir(exist_ok=False)
    write_new(
        output / "experiment.json",
        {
            "phase": args.phase,
            "plan_sha256": digest(args.cases),
            "cases": cases,
            "causal_instruction_sha256": hashlib.sha256(
                CAUSAL_INSTRUCTION.encode()
            ).hexdigest(),
            "context_selection_version": "relevant-limitations/1",
            "context_selection_code_sha256": digest(
                Path(__file__).with_name("evidence.py")
            ),
            "human_gold": False,
            "default_changed": False,
        },
    )
    with smoke_client() as client:
        live = Live(client, api_key(), Ledger(ROOT / "ledger.sqlite3"), output)
        anchor_path = ROOT / "ml036-budget-anchor.json"
        if anchor_path.exists():
            live.reset_at = read(anchor_path)["budget_reset_at"]
        live.balance()
        if live.reset_at is None:
            raise ValueError("budget_reset_at unavailable; no dispatch")
        if not anchor_path.exists():
            write_new(anchor_path, live.budgets[0])
        for case in cases:
            for variant in (7, 8) if args.phase == "critic" else ("full", "relevant"):
                cid = f"{case['id']}-{variant}"
                context = parse_context(case["context"])
                if variant == "relevant":
                    context = relevant_context(context)
                received = []
                failures = []
                calls = [0]

                def complete(
                    body,
                    cid=cid,
                    variant=variant,
                    received=received,
                    failures=failures,
                    calls=calls,
                ):
                    version = (
                        f"critic/{variant}"
                        if args.phase == "critic"
                        else "business-analysis/7"
                    )
                    before = set(output.glob("attempt-*.json"))
                    call_index = calls[0]
                    calls[0] += 1
                    try:
                        raw = live.complete(body, cid, prompt_version=version)
                    except ValueError as exc:
                        created = set(output.glob("attempt-*.json")) - before
                        assert len(created) <= 1
                        failures.append(
                            {
                                "call_index": call_index,
                                "request": body,
                                "code": str(exc),
                                "attempt_id": read(created.pop())["attempt_id"]
                                if created
                                else None,
                            }
                        )
                        raise
                    received.append(
                        (body["response_format"]["json_schema"]["name"], raw)
                    )
                    return raw

                try:
                    trace = (
                        critic_probe(case, variant, complete)
                        if args.phase == "critic"
                        else run(context, complete, model=MODEL)
                    )
                except ValueError as exc:
                    category = (
                        "empty_api_output"
                        if received and received[-1][1] == ""
                        else "schema_error"
                        if isinstance(exc, ValidationError)
                        else "runtime_error"
                    )
                    trace = {
                        "error_type": type(exc).__name__,
                        "technical_category": category,
                        "context": context.model_dump(),
                        "failed_stage": received[-1][0] if received else "dispatch",
                    }
                trace.update(
                    case_id=cid,
                    source_case_id=case["id"],
                    split=case["split"],
                    version=variant if args.phase == "critic" else None,
                    variant=variant,
                    full_context=case["context"],
                    active_fingerprint=input_fingerprint(context),
                    published=False,
                    completion_failures=failures,
                )
                write_new(output / f"result-{cid}.json", trace)
                print(
                    cid,
                    trace.get(
                        "verification_status",
                        trace.get("semantic_review", trace.get("error_type")),
                    ),
                    flush=True,
                )
                if live.stopped:
                    return


if __name__ == "__main__":
    main()
