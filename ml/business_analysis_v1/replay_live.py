"""Replay saved live attempts without network calls; retain failed-schema outcomes."""

import argparse
import json
import sqlite3
from pathlib import Path

from .contracts import DraftV2, parse_context
from .engine import run


def replay(directory):
    attempts = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(directory.glob("attempt-*.json"))
    ]
    results = []
    for saved in sorted(directory.glob("quality-*.json")) + sorted(
        directory.glob("expanded-*.json")
    ):
        original = json.loads(saved.read_text(encoding="utf-8"))
        if original.get("final_draft", {}).get("schema_version") == "analysis-draft/2":
            original["final_draft"] = DraftV2.model_validate(
                original["final_draft"]
            ).model_dump()
        selected = [a for a in attempts if a["case_id"] == saved.stem]
        recorded = original.get("recorded_analyst")
        replay_attempts = (
            [{"status": "ok", "response": recorded["response"]}] if recorded else []
        ) + selected
        responses = iter(replay_attempts)
        context = parse_context(original["context"])

        def complete(body, responses=responses):
            attempt = next(responses)
            if attempt["status"] != "ok":
                raise ValueError(attempt["status"])
            return attempt["response"]

        try:
            trace = run(
                context,
                complete,
                model=original.get("model", "google/gemma-4-26b-a4b-it"),
                critic_model=original.get("critic_model"),
                legacy_numeric=original.get("schema_version") == "analysis-trace/1",
                legacy_feature_citations=original.get("gate_version")
                not in ("quality-gate/3", "quality-gate/4"),
                legacy_numeric_metadata=original.get("gate_version")
                != "quality-gate/4",
            )
            for field in (
                "final_draft",
                "deterministic_findings",
                "semantic_review",
                "verification_status",
                "sources",
            ):
                assert trace[field] == original[field], (saved.name, field)
            status = trace["verification_status"]
        except ValueError as exc:
            assert original.get("error_type") == type(exc).__name__, saved.name
            trace = {"error_type": type(exc).__name__}
            status = type(exc).__name__
        assert next(responses, None) is None, saved.name
        trace["response_origin"] = "offline_replay_of_live_llm"
        trace["recorded_prompt_version"] = original.get("prompt_version")
        trace["recorded_requests"] = [a["request"] for a in selected]
        target = directory / "replay-034"
        target.mkdir(exist_ok=True)
        (target / saved.name).write_text(
            json.dumps(trace, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        results.append(
            {
                "case_id": saved.stem,
                "outcome": status,
                "attempts": len(selected),
                "evidence_equal": "final_draft" in trace,
            }
        )
    with sqlite3.connect(directory.parent / "ledger.sqlite3") as db:
        ids = [
            r[0]
            for r in db.execute(
                "SELECT id FROM attempts WHERE run_id=?", (directory.name,)
            )
        ]
    assert sorted(ids) == sorted(a["attempt_id"] for a in attempts)
    assert sum(r["attempts"] for r in results) == len(attempts)
    return {
        "run_id": directory.name,
        "physical_attempts": len(attempts),
        "cases": results,
        "ledger_matches": True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directories", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps([replay(d) for d in args.directories], indent=2))


if __name__ == "__main__":
    main()
