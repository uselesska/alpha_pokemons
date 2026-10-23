"""Replay NE-05 bodies through old/new public extraction seams with fake HTTP only."""

import importlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

import httpx

from .. import extractor
from ..contracts import Extraction, NewsSnapshot, validate_evidence
from ..pipeline import write_json

BASE = "3d7a2c3"
ROOT = Path("ml/.scratch/ne06")


def old_extractor():
    package = ROOT / "baseline_pkg"
    for name in (
        "__init__.py",
        "extractor.py",
        "pipeline.py",
        "contracts.py",
        "prompts/extract-v2.txt",
    ):
        target = package / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(
            subprocess.check_output(["git", "show", f"{BASE}:ml/news_events_v1/{name}"])
        )
    sys.path.insert(0, str(ROOT.resolve()))
    return importlib.import_module("baseline_pkg.extractor")


def replay(module, news, content, location):
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )
        )
    ) as client:
        try:
            # Each module has its own strict input type; no network client is constructed.
            item = module.NewsSnapshot.model_validate(news)
            event = module.Extractor(location, run_id="offline", http=client).process(
                item
            )
            return {"accepted": True, "event": event.model_dump(mode="json")}
        except module.ProcessingError as error:
            return {
                "accepted": False,
                "code": str(error),
                "reason": getattr(error, "reason", None),
            }


def audit():
    if (ROOT / "audit.json").exists():
        raise ValueError("audit output exists; preserve evidence")
    before = old_extractor()
    examples = json.loads(
        Path("ml/news_events_v1/eval/labels.json").read_text(encoding="utf-8")
    )["examples"]
    records = []
    for phase in ("before", "after", "other", "control"):
        for path in Path("ml/.scratch/ne05").glob(phase + "-*.json"):
            record = json.loads(path.read_text(encoding="utf-8"))
            if "index" in record:
                records.append(record)
    records.sort(key=lambda r: r["physical_attempts_total"])
    assert [r["physical_attempts_total"] for r in records] == list(range(1, 31))
    rows = []
    for record in records:
        number = record["physical_attempts_total"]
        example = examples[record["index"]]
        assert example["news"]["id"] == record["news_id"]
        row = {
            "attempt": number,
            "news_id": record["news_id"],
            "phase": record["phase"],
            "prompt": record["prompt_version"],
            "body_received": bool(record["responses"]),
            "full_generation": "UNVERIFIED: finish_reason not logged",
            "json_valid": None,
            "pydantic_schema_valid": None,
            "baseline_schema_valid": None,
            "evidence_valid": None,
            "category_correct": None,
            "modality_correct": None,
        }
        if not record["responses"]:
            row.update(
                layer="infrastructure",
                reason="response_absent; subtype_unlogged",
                before=None,
                after=None,
            )
            rows.append(row)
            continue
        content = record["responses"][0].get("content", "")
        raw = {}
        try:
            raw = json.loads(content)
            row["json_valid"] = True
        except ValueError:
            row.update(json_valid=False, layer="json", reason="json_syntax")
        if row["json_valid"] and isinstance(raw, dict):
            row["category_correct"] = (
                raw.get("event_type") in example["expected"]["event_types"]
            )
            row["modality_correct"] = (
                raw.get("assertion_status") in example["expected"]["assertion_statuses"]
            )
        if row["json_valid"]:
            try:
                before.Extraction.model_validate_json(content)
                row["baseline_schema_valid"] = True
            except ValueError:
                row["baseline_schema_valid"] = False
            try:
                parsed = Extraction.model_validate_json(content)
                row["pydantic_schema_valid"] = True
                try:
                    validate_evidence(
                        NewsSnapshot.model_validate(example["news"]), parsed
                    )
                    row.update(evidence_valid=True, layer="accepted", reason=None)
                except ValueError:
                    row.update(
                        evidence_valid=False,
                        layer="evidence",
                        reason="evidence_validation",
                    )
            except ValueError:
                row.update(
                    pydantic_schema_valid=False,
                    layer="schema",
                    reason="schema_validation",
                )
        row["before"] = replay(
            before, example["news"], content, ROOT / f"replay-before/{number}"
        )
        row["after"] = replay(
            extractor, example["news"], content, ROOT / f"replay-after/{number}"
        )
        if row["layer"] == "evidence":
            row["reason"] = row["after"]["reason"]
        if row["before"]["accepted"]:
            assert row["before"]["event"]["facts"] == row["after"]["event"]["facts"]
        rows.append(row)
    counts = Counter(row["layer"] for row in rows)
    report = {
        "base_commit": BASE,
        "physical_llm_calls": 0,
        "rows": rows,
        "layer_counts": dict(counts),
    }
    for version in ("before", "after"):
        report[version] = {
            "accepted": sum(
                bool(row[version] and row[version]["accepted"]) for row in rows
            ),
            "accepted_correct_primary_fields": sum(
                bool(
                    row[version]
                    and row[version]["accepted"]
                    and row["category_correct"]
                    and row["modality_correct"]
                )
                for row in rows
            ),
        }
    write_json(ROOT / "audit.json", report)
    print(
        json.dumps(
            {
                "layers": dict(counts),
                "before": report["before"],
                "after": report["after"],
                "live_calls": 0,
            }
        )
    )
    return report


if __name__ == "__main__":
    audit()
