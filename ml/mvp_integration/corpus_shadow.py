"""Read-only MVP v2 report: is the corpus event source not worse than v1 extraction?

Run against a database where the background ran (dev first). No model calls, no
writes. For recent news versions it reports which source the background used,
why the corpus fell back, and, where both a corpus result and a v1 extraction
exist, how their events compare. Downstream it counts accepted Semantic pairs per
source, which is the product-level signal.

    DATABASE_URL=... python -m ml.mvp_integration.corpus_shadow --limit 500
"""

import argparse
import json
import os
from collections import Counter

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from ml.mvp_integration import corpus_events
from ml.mvp_integration.background import VERSION

ACCEPTED = ("direct", "supported_conditional")


def quotes(events):
    return {
        f["quote"]
        for e in events
        if e["status"] != "insufficient_data"
        for f in e["facts"]
    }


def report(conn, limit):
    name = corpus_events.schema()
    installed = conn.execute(
        "SELECT to_regclass(%s) AS t", (name + ".jobs",)
    ).fetchone()["t"]
    rows = conn.execute(
        """SELECT c.news_id,c.status,c.artifact,c.error FROM ml_common_news c
        WHERE c.version=%s ORDER BY c.news_id DESC LIMIT %s""",
        (VERSION, limit),
    ).fetchall()
    counts = Counter()
    events_by_source = Counter()
    overlap = []
    for row in rows:
        artifact = row["artifact"] or {}
        source = artifact.get("source") or ("v1_extraction" if artifact else None)
        counts[f"{source or 'no_artifact'}:{row['status']}"] += 1
        if row["error"] == "waiting_for_event_corpus":
            counts["waiting_for_event_corpus"] += 1
        data = artifact.get("data") or []
        events_by_source[source] += sum(
            e["status"] != "insufficient_data" for e in data
        )
        if not installed or source != "v1_extraction":
            continue
        corpus = conn.execute(
            sql.SQL(
                """SELECT v.payload FROM {s}.jobs j
                JOIN {s}.source_refs r ON r.job_id=j.id AND r.news_version_id=j.news_version_id
                JOIN {s}.event_versions v ON v.event_id=r.event_id AND v.version=r.event_version
                WHERE j.news_version_id=%s AND j.status='completed'"""
            ).format(s=sql.Identifier(name)),
            (row["news_id"],),
        ).fetchall()
        if corpus:
            a = quotes(data)
            b = {f["quote"] for r in corpus for f in r["payload"]["facts"]}
            overlap.append(
                {
                    "news_id": row["news_id"],
                    "v1_events": sum(e["status"] != "insufficient_data" for e in data),
                    "corpus_events": len(corpus),
                    "quote_jaccard": round(len(a & b) / len(a | b), 3)
                    if a | b
                    else None,
                }
            )
    pairs = conn.execute(
        """SELECT c.artifact->>'source' AS source, p.status, count(*) AS n
        FROM ml_common_pairs p JOIN ml_common_news c
          ON c.news_id=p.news_id AND c.version=p.version
        WHERE p.version=%s AND p.status IN ('ready','rejected','failed')
        GROUP BY 1,2""",
        (VERSION,),
    ).fetchall()
    pair_counts = {
        f"{r['source'] or 'v1_extraction'}:{r['status']}": r["n"] for r in pairs
    }
    return {
        "schema_version": "corpus-shadow-report/1",
        "news_checked": len(rows),
        "corpus_installed": bool(installed),
        "news_by_source_and_status": dict(counts),
        "events_by_source": {str(k): v for k, v in events_by_source.items()},
        "pairs_by_source_and_status": pair_counts,
        "accepted_pair_rate_by_source": {
            src: round(
                pair_counts.get(f"{src}:ready", 0)
                / max(
                    1, sum(v for k, v in pair_counts.items() if k.startswith(src + ":"))
                ),
                3,
            )
            for src in ("v1_extraction", corpus_events.SOURCE)
        },
        "both_sources_on_same_news": overlap[:50],
        "note": "Accepted Semantic pairs are not verified relevance; compare rates on similar news, then review samples.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        conn.execute("SET TRANSACTION READ ONLY")
        print(json.dumps(report(conn, args.limit), ensure_ascii=False, indent=1))
