"""Score saved experiment responses; never issue a model request."""

import json
import re
import sys
from pathlib import Path

from ..pipeline import write_json
from .evaluate import ratio
from .experiment import PHASES, ROOT


def score(phase):
    examples = json.loads(
        Path("ml/news_events_v1/eval/labels.json").read_text(encoding="utf-8")
    )["examples"]
    rows = []
    totals = {
        "valid": 0,
        "json_valid": 0,
        "category": 0,
        "assertion": 0,
        "accepted_category": 0,
        "accepted_assertion": 0,
        "fact_supported": 0,
        "facts": 0,
        "reference_matched": 0,
        "reference_total": 0,
        "reference_predicted": 0,
        "numeric_matched": 0,
        "numeric_total": 0,
        "numeric_supported": 0,
        "numeric_predicted": 0,
        "unjustified_abstention": 0,
        "abstained": 0,
        "correct_abstention": 0,
        "should_abstain": 0,
        "answerable": 0,
        "covered": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
    }
    for index in PHASES[phase]:
        path = ROOT / f"{phase}-{index}.json"
        if not path.exists():
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        example = examples[index]
        expected = example["expected"]
        news = example["news"]
        raw = {}
        json_valid = False
        for response in record["responses"]:
            for k in ("prompt_tokens", "completion_tokens"):
                totals[k] += response.get("usage", {}).get(k, 0)
            try:
                raw = json.loads(response.get("content", ""))
                json_valid = True
            except ValueError:
                pass
        if not isinstance(raw, dict):
            raw = {}
        predicted_type = raw.get("event_type")
        if not isinstance(predicted_type, str):
            predicted_type = None
        valid = record["status"] == "VALIDATED"
        category = predicted_type in expected["event_types"]
        assertion = raw.get("assertion_status") in expected["assertion_statuses"]
        abstain = raw.get("status") == "insufficient_data"
        totals["valid"] += valid
        totals["json_valid"] += json_valid
        totals["category"] += category
        totals["assertion"] += assertion
        totals["accepted_category"] += valid and category
        totals["accepted_assertion"] += valid and assertion
        totals["abstained"] += abstain
        totals["should_abstain"] += not expected["answerable"]
        totals["answerable"] += expected["answerable"]
        totals["correct_abstention"] += abstain and not expected["answerable"]
        totals["unjustified_abstention"] += abstain and expected["answerable"]
        facts = raw.get("facts", []) if valid else []
        gold = {(f["field"], f["quote"]) for f in expected["facts"]}
        predicted = {(f["field"], f["quote"]) for f in facts}
        totals["reference_total"] += len(gold)
        totals["reference_predicted"] += len(predicted)
        totals["reference_matched"] += len(gold & predicted)
        totals["covered"] += expected["answerable"] and bool(gold & predicted)
        for fact in facts:
            totals["facts"] += 1
            totals["fact_supported"] += fact["quote"] in news[fact["field"]]
            mentions = fact.get("numbers", [])
            totals["numeric_predicted"] += len(mentions)
            totals["numeric_supported"] += sum(
                bool(re.search(r"\d", n)) and n in fact["quote"] for n in mentions
            )
        gold_numbers = set(
            re.findall(r"\d+(?:[.,]\d+)?", news["title"] + " " + news.get("lead", ""))
        )
        found_numbers = set(
            re.findall(
                r"\d+(?:[.,]\d+)?",
                " ".join(
                    n for f in facts for n in f.get("numbers", []) + f.get("dates", [])
                ),
            )
        )
        totals["numeric_total"] += len(gold_numbers)
        totals["numeric_matched"] += len(gold_numbers & found_numbers)
        rows.append(
            {
                "index": index,
                "news_id": news["id"],
                "title": news["title"],
                "title_only": not news.get("lead"),
                "valid": valid,
                "event_type": predicted_type,
                "expected_types": expected["event_types"],
                "assertion": raw.get("assertion_status"),
                "expected_assertions": expected["assertion_statuses"],
                "status": raw.get("status"),
                "category_correct": category,
                "assertion_correct": assertion,
                "numbers": [n for f in facts for n in f.get("numbers", [])],
                "quotes": [f["quote"] for f in facts],
                "error": record.get("error"),
                "raw_facts": raw.get("facts", []),
            }
        )
    n = len(rows)
    report = {
        "phase": phase,
        "items": n,
        "counts": totals,
        "json_validity": ratio(totals["json_valid"], n),
        "validated": ratio(totals["valid"], n),
        "raw_category_accuracy": ratio(totals["category"], n),
        "raw_assertion_accuracy": ratio(totals["assertion"], n),
        "end_to_end_category_accuracy": ratio(totals["accepted_category"], n),
        "end_to_end_assertion_accuracy": ratio(totals["accepted_assertion"], n),
        "quote_support_precision": ratio(totals["fact_supported"], totals["facts"]),
        "exact_reference_fact_precision": ratio(
            totals["reference_matched"], totals["reference_predicted"]
        ),
        "answerable_coverage": ratio(totals["covered"], totals["answerable"]),
        "exact_reference_fact_recall": ratio(
            totals["reference_matched"], totals["reference_total"]
        ),
        "numeric_mention_precision": ratio(
            totals["numeric_supported"], totals["numeric_predicted"]
        ),
        "numeric_input_coverage": ratio(
            totals["numeric_matched"], totals["numeric_total"]
        ),
        "abstention_precision": ratio(
            totals["correct_abstention"], totals["abstained"]
        ),
        "abstention_recall": ratio(
            totals["correct_abstention"], totals["should_abstain"]
        ),
        "rows": rows,
    }
    classes = {t for row in rows for t in row["expected_types"]} | {
        row["event_type"] for row in rows
    }
    f1 = []
    for category in classes:
        tp = sum(
            row["category_correct"] and row["event_type"] == category for row in rows
        )
        fp = sum(
            not row["category_correct"] and row["event_type"] == category
            for row in rows
        )
        fn = sum(
            category in row["expected_types"] and not row["category_correct"]
            for row in rows
        )
        if 2 * tp + fp + fn:
            f1.append(2 * tp / (2 * tp + fp + fn))
    report["raw_category_macro_f1"] = sum(f1) / len(f1) if f1 else None
    title_only = [row for row in rows if row["title_only"]]
    report["title_only"] = {
        "items": len(title_only),
        "validated": ratio(sum(row["valid"] for row in title_only), len(title_only)),
        "end_to_end_category_accuracy": ratio(
            sum(row["valid"] and row["category_correct"] for row in title_only),
            len(title_only),
        ),
        "end_to_end_assertion_accuracy": ratio(
            sum(row["valid"] and row["assertion_correct"] for row in title_only),
            len(title_only),
        ),
    }
    write_json(ROOT / f"{phase}-metrics.json", report)
    return report


if __name__ == "__main__":
    report = score(sys.argv[1])
    print(json.dumps(report, ensure_ascii=False, indent=2))
