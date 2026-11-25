"""Prepare blind review or compare production date and rank ordering on an export."""

import argparse
import json
from collections import defaultdict
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path

from ml.eval.impact_metrics import ranking_metrics

SNAPSHOT_STATUS = {
    "demo-snapshot/1": "published",
    "feed-ranking-candidates/1": "candidate",
}


def snapshot_rows(snapshot):
    status = SNAPSHOT_STATUS.get(snapshot.get("schema_version"))
    if status is None:
        raise ValueError("expected a published demo snapshot or a candidate projection")
    feeds = defaultdict(list)
    seen = set()
    for entry in snapshot["items"]:
        row = entry["insight"]
        if row["status"] != status:
            continue
        if row["id"] in seen:
            raise ValueError("duplicate card in snapshot")
        seen.add(row["id"])
        if type(row.get("rank_score")) is not int:
            raise ValueError("snapshot requires stored rank_score from migration 0014")
        published = datetime.fromisoformat(row["event_published_at"])
        if published.utcoffset() is None:
            raise ValueError("publication timestamp requires timezone")
        query = f"{row['company_id']}:{row['role']}"
        review_id = sha256(row["id"].encode()).hexdigest()[:24]
        feeds[query].append((row, published, review_id))
    return feeds


def blind_review(feeds):
    for query, rows in sorted(feeds.items()):
        for row, _, review_id in sorted(rows, key=lambda entry: entry[2]):
            card = row["card"]
            yield {
                "query_id": query,
                "review_id": review_id,
                "headline": card["headline"],
                "event": card["event"],
                "why_it_matters": card["why_it_matters"],
                "actions": card.get("actions", []),
                "company_features": [
                    {"ref": feature["ref"], "label": feature["label"]}
                    for feature in card.get("relevance", {}).get("matched_features", [])
                ],
                "sources": card["sources"],
                "grade": None,
            }


def freshness(published, as_of):
    age = (as_of - published.astimezone(UTC).date()).days
    return 12 - age if 0 <= age < 12 else 0


def report(feeds, grades, *, as_of):
    pool, date_order, base_order, rank_order = {}, {}, {}, {}
    for query, rows in feeds.items():
        by_id = sorted(rows, key=lambda entry: entry[0]["id"])
        pool[query] = [entry[2] for entry in by_id]
        date_order[query] = [
            entry[2]
            for entry in sorted(by_id, key=lambda entry: entry[1], reverse=True)
        ]
        base_order[query] = [
            entry[2]
            for entry in sorted(
                by_id,
                key=lambda entry: (entry[0]["rank_score"], entry[1]),
                reverse=True,
            )
        ]
        rank_order[query] = [
            entry[2]
            for entry in sorted(
                by_id,
                key=lambda entry: (
                    entry[0]["rank_score"] + freshness(entry[1], as_of),
                    entry[1],
                ),
                reverse=True,
            )
        ]
    return {
        "as_of": as_of.isoformat(),
        "cards": sum(map(len, pool.values())),
        "companies": len({query.split(":")[0] for query in pool}),
        "feeds_with_at_least_five_cards": sum(
            len(cards) >= 5 for cards in pool.values()
        ),
        "feeds_with_reordering": sum(
            date_order[query] != rank_order[query] for query in pool
        ),
        "feeds_with_top5_membership_change": sum(
            set(date_order[query][:5]) != set(rank_order[query][:5]) for query in pool
        ),
        "feeds_changed_by_freshness": sum(
            base_order[query] != rank_order[query] for query in pool
        ),
        "top5_changes": {
            query: {
                "date": date_order[query][:5],
                "rank": rank_order[query][:5],
                "removed": [
                    card
                    for card in date_order[query][:5]
                    if card not in rank_order[query][:5]
                ],
                "added": [
                    card
                    for card in rank_order[query][:5]
                    if card not in date_order[query][:5]
                ],
            }
            for query in pool
            if date_order[query][:5] != rank_order[query][:5]
        },
        "date": ranking_metrics(pool, grades, date_order),
        "base_rank": ranking_metrics(pool, grades, base_order),
        "rank": ranking_metrics(pool, grades, rank_order),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("blind", "compare"))
    parser.add_argument("snapshot", type=Path)
    parser.add_argument(
        "--grades", type=Path, help="Adjudicated JSON grades by query ID and review ID"
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        help="UTC evaluation day for the rank policy",
    )
    args = parser.parse_args()
    source = args.snapshot.read_bytes()
    snapshot = json.loads(source)
    feeds = snapshot_rows(snapshot)
    if args.command == "blind":
        if args.grades or args.as_of:
            parser.error("--grades and --as-of apply to compare")
        for row in blind_review(feeds):
            print(json.dumps(row, ensure_ascii=False))
    else:
        if args.as_of is None:
            parser.error("compare requires --as-of")
        if snapshot.get("source_cutoff_utc") and args.as_of < date.fromisoformat(
            snapshot["source_cutoff_utc"]
        ):
            parser.error("--as-of precedes the frozen candidate source cutoff")
        grades = json.loads(args.grades.read_bytes()) if args.grades else {}
        result = report(feeds, grades, as_of=args.as_of)
        result["cohort"] = SNAPSHOT_STATUS[snapshot["schema_version"]]
        result["snapshot_sha256"] = sha256(source).hexdigest()
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
