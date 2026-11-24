"""Blind review sheet for accepted Semantic pairs from paired Light A/B runs.

Each accepted decision (either arm) becomes one row: event facts, the company's
observed features and the proposed bridge, without the arm, the Light research or
the other arm's answer. Rows are shuffled with a fixed seed; the arm key is written
to a separate file that reviewers must not open. Two reviewers label independently.
"""

import argparse
import csv
import json
import random
from pathlib import Path

ACCEPTED = {"direct", "supported_conditional"}
LABELS = "relevant | conditional_plausible | not_relevant | insufficient_data"


def rows_from(run):
    manifest = json.loads((run / "ab-manifest.private.json").read_text())
    cases = {c["case_id"]: c for c in manifest["cases"]}
    for path in sorted((run / "ab").glob("attempt-*.json")):
        attempt = json.loads(path.read_text())
        result = (attempt.get("validation") or {}).get("result") or {}
        if result.get("decision") not in ACCEPTED:
            continue
        case = cases[attempt["case_id"]]
        context = json.loads(case["baseline"]["messages"][1]["content"])
        features = {f["id"]: f for f in context["company_features"]}
        light_context = json.loads(case["with_light"]["messages"][1]["content"])
        features.update({f["id"]: f for f in light_context["company_features"]})
        cited = [features[i] for i in result["company_feature_refs"] if i in features]
        yield {
            "source": f"{run.parent.name}/{run.name}/{attempt['case_id']}/{attempt['arm']}",
            "selection_kind": case.get("selection_kind", ""),
            "event_facts": "\n".join(f["quote"] for f in context["event_facts"]),
            "company_activity": next(
                (
                    f["value"]
                    for f in context["company_features"]
                    if f["path"] == "raw.MAINOKVED_NAME"
                ),
                "",
            ),
            "all_company_features": "\n".join(
                f"{f['path']}: {f['value']}" for f in context["company_features"]
            ),
            "cited_features": "\n".join(f"{f['path']}: {f['value']}" for f in cited),
            "proposed_bridge": result["economic_bridge"],
            "realization_conditions": "\n".join(result["realization_conditions"]),
        }


def build(runs, output, seed):
    rows = [row for run in runs for row in rows_from(run)]
    random.Random(seed).shuffle(rows)
    output.mkdir(parents=True, exist_ok=False)
    key = []
    fields = [
        "item",
        "event_facts",
        "company_activity",
        "all_company_features",
        "cited_features",
        "proposed_bridge",
        "realization_conditions",
        "label",
        "comment",
    ]
    with (output / "review-sheet.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for number, row in enumerate(rows, 1):
            key.append(
                {
                    "item": number,
                    "source": row["source"],
                    "kind": row["selection_kind"],
                }
            )
            writer.writerow(
                {
                    "item": number,
                    **{k: row[k] for k in fields[1:7]},
                    "label": "",
                    "comment": "",
                }
            )
    (output / "KEY-do-not-open-before-labeling.json").write_text(
        json.dumps(key, ensure_ascii=False, indent=1)
    )
    (output / "INSTRUCTIONS.md").write_text(
        "Каждый проверяющий заполняет свою копию review-sheet.csv, не обсуждая её с другим.\n"
        f"label: {LABELS}.\n"
        "relevant — событие существенно касается компании по её наблюдаемым признакам;\n"
        "conditional_plausible — связь правдоподобна при названных условиях;\n"
        "not_relevant — связь натянута или противоречит признакам;\n"
        "insufficient_data — по данным нельзя решить.\n"
        "Файл KEY открывать только после разметки обоими проверяющими.\n",
        encoding="utf-8",
    )
    return len(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261124)
    args = parser.parse_args()
    print(json.dumps({"items": build(args.run, args.output, args.seed)}))
