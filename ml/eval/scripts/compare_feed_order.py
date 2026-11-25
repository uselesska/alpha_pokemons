"""Compare feed ordering policies on a frozen demo-snapshot/1."""

import argparse
import json
from collections import defaultdict
from datetime import UTC, date, datetime
from hashlib import sha256
from math import log2
from pathlib import Path

CONFIRMED_MODALITIES = {"occurred", "announced"}
MODALITIES = CONFIRMED_MODALITIES | {"proposed", "forecast", "opinion", "uncertain"}
URGENT_DAYS = 14


def sort_cards(rows, score):
    by_id = sorted(rows, key=lambda row: row["id"])
    return sorted(by_id, key=lambda row: (score(row), row["published_at"]), reverse=True)


def dcg(ids, grades):
    return sum((2 ** grades[card_id] - 1) / log2(rank + 2) for rank, card_id in enumerate(ids))


def relevance_score(row):
    return row["relevance"] if row["relevance"] is not None else -1


def score_value(value):
    return type(value) in (int, float) and 0 <= value <= 1


def evidence_priority(signals, published_ids, as_of):
    if not isinstance(signals, dict) or not signals.keys() <= published_ids:
        raise ValueError("signals must map published card IDs to evidence records")
    priorities = {}
    for card_id, record in signals.items():
        if not isinstance(record, dict) or not record.keys() <= {"modality", "evidence_ref", "action_due_on"}:
            raise ValueError(f"invalid evidence record: {card_id}")
        modality = record.get("modality")
        reference = record.get("evidence_ref")
        if not isinstance(modality, str) or modality not in MODALITIES:
            raise ValueError(f"unknown event modality: {card_id}")
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError(f"missing evidence reference: {card_id}")
        due_on = record.get("action_due_on")
        days = None
        if due_on is not None:
            try:
                deadline = date.fromisoformat(due_on)
                if deadline.isoformat() != due_on:
                    raise ValueError("expected calendar date")
            except (TypeError, ValueError) as error:
                raise ValueError(f"action_due_on must be YYYY-MM-DD: {card_id}") from error
            days = (deadline - as_of).days
        confirmed = modality in CONFIRMED_MODALITIES
        urgency = URGENT_DAYS + 1 - days if confirmed and days is not None and 0 <= days <= URGENT_DAYS else 0
        priorities[card_id] = confirmed, urgency
    return priorities


def compare(snapshot, *, k=5, grades=None, signals=None, as_of=None):
    if snapshot["schema_version"] != "demo-snapshot/1":
        raise ValueError("expected demo-snapshot/1")
    if type(k) is not int or k < 1:
        raise ValueError("k must be positive")
    if (signals is None) != (as_of is None) or (as_of is not None and type(as_of) is not date):
        raise ValueError("signals and an as_of date must be provided together")
    feeds = defaultdict(list)
    seen = set()
    for item in snapshot["items"]:
        row = item["insight"]
        if row["status"] != "published":
            continue
        card_id = row["id"]
        if card_id in seen:
            raise ValueError(f"duplicate published card: {card_id}")
        seen.add(card_id)
        published_at = datetime.fromisoformat(row["event_published_at"])
        if published_at.utcoffset() is None:
            raise ValueError(f"event_published_at requires a timezone: {card_id}")
        if as_of is not None and published_at.astimezone(UTC).date() > as_of:
            raise ValueError(f"published after the evaluation date: {card_id}")
        relevance = (row["card"].get("relevance") or {}).get("score")
        if not score_value(row["impact_score"]) or (relevance is not None and not score_value(relevance)):
            raise ValueError(f"invalid score: {card_id}")
        feeds[row["company_id"], row["role"]].append(
            {
                "id": card_id,
                "published_at": published_at,
                "impact": row["impact_score"],
                "relevance": relevance,
            }
        )
    if grades is not None and (
        not isinstance(grades, dict)
        or not grades.keys() <= seen
        or any(type(grade) is not int or grade not in range(4) for grade in grades.values())
    ):
        raise ValueError("grades must map published card IDs to integers from 0 to 3")

    priorities = evidence_priority(signals, seen, as_of) if signals is not None else None

    results = []
    for (company, role), rows in sorted(feeds.items()):
        current = sort_cards(rows, lambda row: row["impact"])
        proposal = sort_cards(rows, relevance_score)
        current_ids = [row["id"] for row in current]
        proposal_ids = [row["id"] for row in proposal]
        old, new = current_ids[:k], proposal_ids[:k]
        missing_labels = sum(card_id not in grades for card_id in current_ids) if grades is not None else None
        ndcg = None
        if missing_labels == 0:
            ideal = sorted(current_ids, key=grades.__getitem__, reverse=True)[:k]
            best = dcg(ideal, grades)
            if best:
                ndcg = {"current": dcg(old, grades) / best, "relevance_first": dcg(new, grades) / best}
        evidence_result = {}
        if priorities is not None:

            def evidence_key(row):
                if row["relevance"] is None:
                    return -1, False, 0
                return row["relevance"], *priorities.get(row["id"], (False, 0))

            modality_top = [row["id"] for row in sort_cards(rows, lambda row: evidence_key(row)[:2])[:k]]
            evidence_top = [row["id"] for row in sort_cards(rows, evidence_key)[:k]]
            evidence_result = {
                "modality_tiebreak_top": modality_top,
                "evidence_tiebreak_top": evidence_top,
                "cards_with_evidence_signals": sum(row["id"] in priorities for row in rows),
                "modality_tiebreak_top_changed": modality_top != new,
                "deadline_tiebreak_top_changed": evidence_top != modality_top,
                "evidence_tiebreak_top_changed": evidence_top != new,
                "evidence_tiebreak_membership_changed": set(evidence_top) != set(new),
            }
            if ndcg is not None:
                ndcg["modality_tiebreak"] = dcg(modality_top, grades) / best
                ndcg["evidence_tiebreak"] = dcg(evidence_top, grades) / best
        results.append(
            {
                "company_id": company,
                "role": role,
                "cards": len(rows),
                "zero_impact_cards": sum(row["impact"] == 0 for row in rows),
                "missing_relevance": sum(row["relevance"] is None for row in rows),
                "distinct_relevance_scores": len({row["relevance"] for row in rows if row["relevance"] is not None}),
                "order_changed": current_ids != proposal_ids,
                "top_order_changed": old != new,
                "top_membership_changed": set(old) != set(new),
                "current_top": old,
                "relevance_first_top": new,
                "missing_labels": missing_labels,
                "ndcg_at_k": ndcg,
                **evidence_result,
            }
        )
    comparable = [row["ndcg_at_k"] for row in results if row["cards"] >= 2 and row["ndcg_at_k"] is not None]
    report = {
        "k": k,
        "published_cards": len(seen),
        "feeds": len(results),
        "feeds_with_multiple_cards": sum(row["cards"] >= 2 for row in results),
        "feeds_with_changed_order": sum(row["order_changed"] for row in results),
        "feeds_with_changed_top_order": sum(row["top_order_changed"] for row in results),
        "feeds_with_changed_top_membership": sum(row["top_membership_changed"] for row in results),
        "ndcg_comparable_feeds": len(comparable),
        "mean_ndcg_at_k": (
            {key: sum(row[key] for row in comparable) / len(comparable) for key in comparable[0]}
            if comparable
            else None
        ),
        "per_feed": results,
    }
    if priorities is not None:
        report.update(
            evidence_as_of=as_of.isoformat(),
            cards_with_evidence_signals=len(priorities),
            cards_with_urgent_deadlines=sum(urgency > 0 for _, urgency in priorities.values()),
            feeds_with_modality_tiebreak_top_change=sum(row["modality_tiebreak_top_changed"] for row in results),
            feeds_with_deadline_tiebreak_top_change=sum(row["deadline_tiebreak_top_changed"] for row in results),
            feeds_with_evidence_tiebreak_top_change=sum(row["evidence_tiebreak_top_changed"] for row in results),
            feeds_with_evidence_tiebreak_membership_change=sum(
                row["evidence_tiebreak_membership_changed"] for row in results
            ),
        )
        if comparable:
            report["paired_ndcg_at_k"] = {
                f"{candidate}_vs_{baseline}": {
                    "improved": sum(row[candidate] > row[baseline] for row in comparable),
                    "worsened": sum(row[candidate] < row[baseline] for row in comparable),
                    "tied": sum(row[candidate] == row[baseline] for row in comparable),
                }
                for candidate, baseline in (
                    ("relevance_first", "current"),
                    ("modality_tiebreak", "relevance_first"),
                    ("evidence_tiebreak", "modality_tiebreak"),
                )
            }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--grades", type=Path, help="JSON object with independent utility grades by card ID")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--signals", type=Path, help="JSON object with source-backed ranking signals by card ID")
    parser.add_argument("--as-of", type=date.fromisoformat, help="evaluation date for action deadlines")
    args = parser.parse_args()

    source = args.snapshot.read_bytes()
    labels = args.grades.read_bytes() if args.grades else None
    grades = json.loads(labels) if labels is not None else None
    if labels is not None and not isinstance(grades, dict):
        parser.error("--grades must contain a JSON object")
    if (args.signals is None) != (args.as_of is None):
        parser.error("--signals and --as-of must be passed together")
    signal_bytes = args.signals.read_bytes() if args.signals else None
    signals = json.loads(signal_bytes) if signal_bytes is not None else None
    report = compare(json.loads(source), k=args.k, grades=grades, signals=signals, as_of=args.as_of)
    if signal_bytes is not None:
        report["signals_sha256"] = sha256(signal_bytes).hexdigest()
    report["snapshot_sha256"] = sha256(source).hexdigest()
    if labels is not None:
        report["grades_sha256"] = sha256(labels).hexdigest()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
