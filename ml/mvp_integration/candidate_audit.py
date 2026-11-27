"""Read-only shortlist fanout audit. Never creates jobs or calls a model.

python -m ml.mvp_integration.candidate_audit
python -m ml.mvp_integration.candidate_audit --csv data/news-ml-snapshot/news.csv
"""

import argparse
import csv
import json
import os
from collections import Counter, defaultdict
from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row

from ml.mvp_integration.background import VERSION, shortlist
from ml.mvp_integration.feed_flow import profiles
from ml.semantic_feed_v1.semantic import fingerprint


def summarize(rows, profile_hashes, *, news_count=None):
    reasons, sole, combinations, states, cohorts = (Counter() for _ in range(5))
    fanout = defaultdict(set)
    current_fanout = defaultdict(set)
    company_pairs = Counter()
    total = 0
    for row in rows:
        total += 1
        current_profile = row["profile_hash"] == profile_hashes.get(row["company_id"])
        current_news = row.get("current_news", True)
        active = row.get("active_recent", False)
        cohorts[
            "current_profile" if current_profile else "stale_or_unknown_profile"
        ] += 1
        cohorts["current_news" if current_news else "superseded_news"] += 1
        cohorts["active_last_7d" if active else "inactive_last_7d"] += 1
        if row.get("active_ever", False):
            cohorts["active_ever"] += 1
        if row["priority"] <= 0:
            cohorts["zero_or_negative_priority"] += 1
        states[row["status"]] += 1
        reasons_value = row["reasons"]
        if isinstance(reasons_value, dict):
            # event-discovery/4: primary channel and macro flag instead of rules.
            reasons_value = [
                "v4:" + reasons_value["primary"],
                "v4:macro" if reasons_value["macro"] else "v4:specific",
            ]
        values = sorted(set(reasons_value))
        reasons.update(values)
        combinations[" + ".join(values)] += 1
        if len(values) == 1:
            sole[values[0]] += 1
        fanout[row["news_id"]].add(row["company_id"])
        company_pairs[row["company_id"]] += 1
        if current_profile and current_news:
            current_fanout[row["news_id"]].add(row["company_id"])
    sizes = sorted(map(len, fanout.values()))
    histogram = Counter(map(len, fanout.values()))
    return {
        "schema_version": "candidate-audit/1",
        "total_pair_rows": total,
        "supported_companies": len(profile_hashes),
        "news_with_pairs": len(fanout),
        "registered_news": news_count,
        "mean_companies_per_news_with_pairs": round(sum(sizes) / len(sizes), 2)
        if sizes
        else 0,
        "max_companies_per_news": max(sizes, default=0),
        "companies_per_news_histogram": dict(sorted(histogram.items())),
        "reasons_pair_counts_nonexclusive": dict(reasons.most_common()),
        "sole_reason_pair_counts": dict(sole.most_common()),
        "reason_combinations": dict(combinations.most_common()),
        "status_counts": dict(states),
        "cohort_counts": dict(cohorts),
        "top_company_pair_counts": dict(company_pairs.most_common(12)),
        "highest_fanout_news": [
            {
                "news_id": news_id,
                "companies": len(companies),
                "current_companies": len(current_fanout[news_id]),
            }
            for news_id, companies in sorted(
                fanout.items(), key=lambda x: (-len(x[1]), str(x[0]))
            )[:12]
        ],
        "note": "Candidate rows are not relevance judgements or LLM request counts. Active contexts change ordering, not eligibility.",
    }


def database_report(conn):
    rows = conn.execute(
        """SELECT p.news_id,p.company_id,p.profile_hash,p.reasons,p.priority,p.status,
        EXISTS (SELECT 1 FROM current_news_inputs n WHERE n.id=p.news_id) AS current_news,
        EXISTS (SELECT 1 FROM ml_feed_contexts f WHERE f.company_id=p.company_id) AS active_ever,
        EXISTS (SELECT 1 FROM ml_feed_contexts f WHERE f.company_id=p.company_id
          AND f.last_requested>now()-interval '7 days') AS active_recent
        FROM ml_common_pairs p WHERE p.version=%s""",
        (VERSION,),
    ).fetchall()
    news_count = conn.execute(
        "SELECT count(*) AS n FROM ml_common_news WHERE version=%s", (VERSION,)
    ).fetchone()["n"]
    return summarize(
        rows,
        {uid: fingerprint(p) for uid, p in profiles().items()},
        news_count=news_count,
    )


def csv_report(path):
    """Local reproduction of current discovery; not a measurement of production."""
    catalog = profiles()
    hashes = {uid: fingerprint(p) for uid, p in catalog.items()}
    pairs, news_count = [], 0
    with open(path, encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if (
                row["date_guessed"].lower() != "false"
                or row["text_origin"] not in ("article", "feed_content")
                or len(row["body"]) < 200
            ):
                continue
            news_count += 1
            news = SimpleNamespace(title=row["title"], body=row["body"])
            for uid, profile in catalog.items():
                reasons, priority = shortlist(profile, news)
                if reasons:
                    pairs.append(
                        {
                            "news_id": row["id"],
                            "company_id": uid,
                            "profile_hash": hashes[uid],
                            "reasons": reasons,
                            "priority": priority,
                            "status": "offline_candidate",
                        }
                    )
    result = summarize(pairs, hashes, news_count=news_count)
    result["scope"] = "offline_csv_reproduction_not_production"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv")
    args = parser.parse_args()
    if args.csv:
        result = csv_report(args.csv)
    else:
        with psycopg.connect(
            os.environ["DATABASE_URL"],
            row_factory=dict_row,
            connect_timeout=8,
            options="-c default_transaction_read_only=on -c statement_timeout=15000",
        ) as conn:
            result = database_report(conn)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
