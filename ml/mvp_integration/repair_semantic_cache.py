"""Revalidate failed pairs using exact cached requests only; never dispatch LLMs.

Dry-run by default. Stop the common worker before --apply; a shared advisory lock
also prevents concurrent common-stage writes. Incomplete caches stay failed.
"""

import argparse
import json
import os
from threading import Event
from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row

from ml.fulltext_recommendations import assess_event, features
from ml.fulltext_recommendations.contracts import News
from ml.fulltext_recommendations.inference import Inference
from ml.mvp_integration import background as bg
from ml.semantic_feed_v1.semantic import fingerprint


def recover(row, profile, inference):
    news = News.model_validate(row["payload"])
    if row["source_hash"] != fingerprint(news.model_dump()):
        raise ValueError("source_hash_mismatch")
    saved = bg.unpack(
        {"artifact": row["news_artifact"], "artifact_hash": row["news_artifact_hash"]}
    )
    events, receipts = bg.replay_events(saved, news, inference)
    bg.attach(inference, receipts)
    item = SimpleNamespace(
        company_id=row["company_id"],
        news=news,
        company_profile=profile,
        pipeline_version="fulltext-role-alfa/2",
    )
    data = []
    for event in events:
        if event["status"] == "insufficient_data":
            continue
        validation, trace, errors = assess_event(
            item, event, features(profile), inference
        )
        if validation is None:
            raise ValueError("cached_semantic_still_invalid")
        data.append({"validation": validation, "trace": trace, "errors": errors})
    status = (
        "ready"
        if any(
            x["validation"]["result"]["decision"] in ("direct", "supported_conditional")
            for x in data
        )
        else "rejected"
    )
    return status, data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    if not 1 <= args.limit <= 200:
        parser.error("limit must be 1..200")
    known = bg.profiles()
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        locked = conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended('ml-common-stage-worker',0)) AS ok"
        ).fetchone()["ok"]
        if not locked:
            raise SystemExit("common_worker_busy_stop_it_before_repair")
        rows = conn.execute(
            """SELECT p.*,n.payload,c.source_hash,
            c.artifact AS news_artifact,c.artifact_hash AS news_artifact_hash
            FROM ml_common_pairs p JOIN ml_common_news c USING(news_id,version)
            JOIN current_news_inputs n ON n.id=p.news_id
            WHERE p.version=%s AND p.status='failed' AND c.status='ready'
            AND p.error='stage_failed_requires_review'
            ORDER BY p.updated_at DESC LIMIT %s""",
            (bg.VERSION, args.limit),
        ).fetchall()
        for row in rows:
            summary = {"news_id": row["news_id"], "company_id": row["company_id"]}
            profile = known.get(row["company_id"])
            if profile is None or fingerprint(profile) != row["profile_hash"]:
                print(json.dumps({**summary, "outcome": "stale_profile_skipped"}))
                continue
            context = SimpleNamespace(cancelled=Event(), remaining_seconds=120)
            inference = Inference(context, live=False)
            try:
                status, data = recover(row, profile, inference)
                if args.apply:
                    keys = {
                        k: row[k]
                        for k in ("news_id", "version", "company_id", "profile_hash")
                    }
                    bg._finish(conn, "ml_common_pairs", keys, status, inference, data)
                print(
                    json.dumps(
                        {
                            **summary,
                            "outcome": status,
                            "applied": args.apply,
                            "events": len(data),
                            "cache_hits": len(inference.receipts),
                        }
                    )
                )
            except (ValueError, OSError) as exc:
                # No provider text, source content or credentials in reports.
                print(
                    json.dumps(
                        {
                            **summary,
                            "outcome": "unchanged_requires_review",
                            "error_type": type(exc).__name__,
                        }
                    )
                )
            finally:
                inference.close()
        print(
            json.dumps(
                {"checked": len(rows), "new_llm_requests": 0, "applied": args.apply}
            )
        )


if __name__ == "__main__":
    main()
