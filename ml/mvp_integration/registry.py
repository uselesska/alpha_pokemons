"""Load the small cached demonstration cohort through the real worker.

Deduplicates company/news/role cases, keeps pipeline variants separate from
event counts, and prepares pending review packages. Never publishes cards.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from ml.mvp_integration.review import prepare
from ml.mvp_integration.smoke import OUTPUT, ROOT
from ml.semantic_feed_v1.semantic import fingerprint


def select_cases(report):
    priorities = {
        "fulltext-role-alfa/2": 3,
        "fulltext-role-alfa/1": 2,
        "fulltext-role/1": 1,
    }
    selected = {}
    for case in report["replays"]:
        if case.get("outcome") != "candidate" or not case.get(
            "matches_any_saved_output"
        ):
            continue
        unit = (case["company_id"], case["news_id"], case["role"])
        old = selected.get(unit)
        if (
            old is None
            or priorities[case["pipeline_version"]]
            > priorities[old["pipeline_version"]]
        ):
            selected[unit] = case
    return [selected[key] for key in sorted(selected)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--audit",
        type=Path,
        default=ROOT / "ml/.scratch/ml-audit-handoff/full-replay-audit.json",
    )
    args = parser.parse_args()
    cases = select_cases(json.loads(args.audit.read_text()))
    registry = {
        "schema_version": "demo-case-registry/1",
        "new_paid_calls": 0,
        "cases": [],
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(
        os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=True
    ) as conn:
        for case in cases:
            identity = {
                "company_id": case["company_id"],
                "role": case["role"],
                "news_id": case["news_id"],
                "source_version": case["news_version"],
                "pipeline": case["pipeline_version"],
            }
            key = fingerprint(identity)[:16]
            directory = OUTPUT / "cases" / key
            directory.mkdir(parents=True, exist_ok=True)
            command = [
                sys.executable,
                "-m",
                "ml.mvp_integration.smoke",
                "--company",
                case["company_id"],
                "--role",
                case["role"],
                "--news",
                case["news_id"],
                "--version",
                str(case["news_version"]),
                "--pipeline",
                case["pipeline_version"],
                "--expect",
                "candidate",
            ]
            with (directory / "worker.log").open("w") as log:
                subprocess.run(
                    command,
                    cwd=ROOT,
                    env=os.environ.copy(),
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    check=True,
                )
            outcome = json.loads((directory / "worker-smoke.json").read_text())
            candidate_id = outcome["candidate_id"]
            if outcome["verification_status"] == "approved":
                row = conn.execute(
                    "SELECT i.card FROM ml_candidate_reviews r JOIN insights i ON i.id=r.insight_id WHERE r.candidate_id=%s",
                    (candidate_id,),
                ).fetchone()
                if row is None:
                    raise ValueError("approved_candidate_missing_publication_receipt")
                card = row["card"]
                entry = {
                    "candidate_id": candidate_id,
                    "company_id": case["company_id"],
                    "role": case["role"],
                    "news_id": case["news_id"],
                    "source_version": case["news_version"],
                    "pipeline_version": case["pipeline_version"],
                    "topic": card["event"]["event_type"],
                    "verification_status": "approved",
                    "human_approved": True,
                    "insight_id": card["id"],
                    "card_hash": fingerprint(card),
                }
            else:
                entry = prepare(
                    conn,
                    candidate_id,
                    output_dir=directory,
                    source_version=case["news_version"],
                )
            entry.update(
                case_key=key,
                cache_hits=outcome["cache_hits"],
                new_paid_calls=0,
                ledger_unchanged=outcome["ledger_unchanged"],
            )
            registry["cases"].append(entry)
            # Incremental checkpoint: a later error never hides already completed cases.
            (OUTPUT / "demo-case-registry.private.json").write_text(
                json.dumps(registry, ensure_ascii=False, indent=2)
            )
            print(
                json.dumps(
                    {
                        "company": entry["company_id"],
                        "role": entry["role"],
                        "topic": entry["topic"],
                        "candidate_id": candidate_id,
                        "state": entry["verification_status"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
    registry.update(
        unique_cases=len(registry["cases"]),
        companies=len({r["company_id"] for r in registry["cases"]}),
        roles=sorted({r["role"] for r in registry["cases"]}),
        topics=sorted({r["topic"] for r in registry["cases"]}),
    )
    (OUTPUT / "demo-case-registry.private.json").write_text(
        json.dumps(registry, ensure_ascii=False, indent=2)
    )
    lines = [
        "# Реестр демонстрационных карточек",
        "",
        "Новые карточки не опубликованы: ожидают проверки человеком.",
        "",
        "| Компания | Роль | Тема | Версия источника | Статус | Просмотр |",
        "|---|---|---|---|---|---|",
    ]
    for row in registry["cases"]:
        link = (
            f"[Открыть]({row['review']})" if row.get("review") else "Уже опубликована"
        )
        lines.append(
            f"| {row['company_id']} | {row['role']} | {row['topic']} | {row['source_version']} | {row['verification_status']} | {link} |"
        )
    (OUTPUT / "REVIEW_REGISTRY.md").write_text("\n".join(lines) + "\n")
    print(
        json.dumps(
            {key: value for key, value in registry.items() if key != "cases"},
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
