"""Explicit human-reviewed publication; never called by the background worker."""

import argparse
import json
import os
from datetime import datetime
from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ml.mvp_integration.presentation import present
from ml.mvp_integration.review import load_candidate
from ml.mvp_integration.trace_bridge import steps as verified_steps
from ml.semantic_feed_v1.semantic import fingerprint


def validate_review(review, candidate, card):
    delegated = (
        review.get("schema_version") == "ml-delegated-review/1"
        and review.get("human_approved") is False
    )
    if not delegated and (
        review.get("schema_version") != "ml-human-review/1"
        or review.get("human_approved") is not True
    ):
        raise ValueError("explicit_human_review_required")
    if not isinstance(review.get("reviewer"), str) or not review["reviewer"].strip():
        raise ValueError("reviewer_required")
    if review.get("candidate_hash") != fingerprint(candidate) or review.get(
        "card_hash"
    ) != fingerprint(card):
        raise ValueError("review_does_not_match_content")
    reviewed_at = datetime.fromisoformat(review["reviewed_at"])
    if reviewed_at.utcoffset() is None:
        raise ValueError("review_timestamp_requires_timezone")
    return reviewed_at


def publish(conn, candidate_id, card, review):
    # The caller supplies an existing connection; all writes share one transaction.
    with conn.transaction():
        row = conn.execute(
            "SELECT verification_status FROM insight_candidates WHERE id=%s FOR UPDATE",
            (candidate_id,),
        ).fetchone()
        if row is None or row["verification_status"] == "rejected":
            raise ValueError("candidate_not_reviewable")
        candidate, item = load_candidate(conn, candidate_id)
        if review.get("schema_version") == "ml-delegated-review/1":
            from ml.mvp_integration.autonomous import validate_delegation

            validate_delegation(conn, review, candidate, item)
        reviewed_at = validate_review(review, candidate, card)
        if review.get("candidate_id") != candidate_id:
            raise ValueError("review_candidate_identity_mismatch")
        expected = present(
            candidate, item, ratings=review["ratings"], created_at=card["created_at"]
        )
        if expected != card:
            raise ValueError("card_not_derived_from_validated_candidate")
        reviewer = conn.execute(
            "SELECT access_role,active FROM users WHERE id=%s", (review["reviewer"],)
        ).fetchone()
        if not reviewer or reviewer["access_role"] != "admin" or not reviewer["active"]:
            raise ValueError("active_admin_reviewer_required")
        conn.execute("""CREATE TABLE IF NOT EXISTS ml_candidate_reviews (
            candidate_id bigint PRIMARY KEY REFERENCES insight_candidates(id),
            candidate_hash text NOT NULL, card_hash text NOT NULL,
            reviewer_id text NOT NULL REFERENCES users(id), reviewed_at timestamptz NOT NULL,
            receipt jsonb NOT NULL, insight_id text NOT NULL REFERENCES insights(id)
        )""")
        existing = conn.execute(
            "SELECT candidate_hash,card_hash,insight_id FROM ml_candidate_reviews WHERE candidate_id=%s",
            (candidate_id,),
        ).fetchone()
        if existing:
            if existing["candidate_hash"] != fingerprint(candidate) or existing[
                "card_hash"
            ] != fingerprint(card):
                raise ValueError("published_review_conflict")
            return existing["insight_id"]
        if row["verification_status"] != "review_required":
            raise ValueError("candidate_already_reviewed_without_receipt")
        timeline = verified_steps(candidate, card)
        identity = item.company_id + ":" + item.role + ":" + item.news.url
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (identity,)
        )
        head = conn.execute(
            """SELECT version_id FROM news_input_heads h WHERE h.source_news_id=%s
            AND EXISTS (SELECT 1 FROM current_news_inputs n WHERE n.id=h.version_id)
            FOR SHARE OF h""",
            (item.news.id,),
        ).fetchone()
        if not head or head["version_id"] != item.news_input_version_id:
            raise ValueError("superseded_news_version")
        plan = [step["summary"] for step in timeline]
        conn.execute(
            """INSERT INTO agent_traces(id,purpose,company_id,role,insight_id,status,outcome,
            plan,steps_count,critic_iterations,started_at,finished_at,prompt_tokens,completion_tokens)
            VALUES(%s,'feed',%s,%s,%s,'completed','relevant',%s,6,1,%s,%s,%s,%s)""",
            (
                card["trace_id"],
                item.company_id,
                item.role,
                card["id"],
                Jsonb(plan),
                card["created_at"],
                reviewed_at,
                timeline[0]["proof"]["usage"]["prompt_tokens"],
                timeline[0]["proof"]["usage"]["completion_tokens"],
            ),
        )
        for step in timeline:
            conn.execute(
                """INSERT INTO agent_trace_steps(trace_id,seq,stage,name,status,summary,source_ids,feature_refs,output)
                VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    card["trace_id"],
                    step["seq"],
                    step["stage"],
                    step["name"],
                    step["status"],
                    step["summary"],
                    step["source_ids"],
                    step["feature_refs"],
                    Jsonb(step["proof"]),
                ),
            )
        conn.execute(
            "INSERT INTO insights(id,company_id,role,card,status,news_version_id) VALUES(%s,%s,%s,%s,'published',%s)",
            (
                card["id"],
                item.company_id,
                item.role,
                Jsonb(card),
                item.news_input_version_id,
            ),
        )
        superseded = conn.execute(
            """UPDATE insights SET status='hidden' WHERE company_id=%s AND role=%s AND id<>%s
            AND status='published' AND card#>>'{sources,0,url}'=%s
            AND (news_version_id IS NULL OR news_version_id=%s OR news_version_id IN (SELECT version_id FROM news_input_heads)) RETURNING id""",
            (
                item.company_id,
                item.role,
                card["id"],
                item.news.url,
                item.news_input_version_id,
            ),
        ).fetchall()
        conn.execute(
            """INSERT INTO ml_candidate_reviews(candidate_id,candidate_hash,card_hash,reviewer_id,reviewed_at,receipt,insight_id)
            VALUES(%s,%s,%s,%s,%s,%s,%s)""",
            (
                candidate_id,
                fingerprint(candidate),
                fingerprint(card),
                review["reviewer"],
                reviewed_at,
                Jsonb(review),
                card["id"],
            ),
        )
        conn.execute(
            "UPDATE insight_candidates SET verification_status='approved' WHERE id=%s",
            (candidate_id,),
        )
        conn.execute(
            """INSERT INTO audit_events(source,kind,user_id,company_id,access_role,action,target,status,details)
            VALUES('py-ai','tool_call',%s,%s,'admin','reviewed_candidate_publish',%s,'ok',%s)""",
            (
                review["reviewer"],
                item.company_id,
                card["id"],
                Jsonb(
                    {
                        "candidate_id": candidate_id,
                        "candidate_hash": fingerprint(candidate),
                        "card_hash": fingerprint(card),
                        "new_paid_calls": timeline[0]["proof"]["new_calls"],
                        "review_mode": review["schema_version"],
                        "superseded_insights": [row["id"] for row in superseded],
                    }
                ),
            ),
        )
        return card["id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review-file", type=Path, required=True)
    parser.add_argument("--card-file", type=Path, required=True)
    args = parser.parse_args()
    review = json.loads(args.review_file.read_text())
    card = json.loads(args.card_file.read_text())
    # Stop before connecting when the local review package is still pending.
    if review.get("human_approved") is not True:
        raise SystemExit("explicit_human_review_required")
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        insight_id = publish(conn, review["candidate_id"], card, review)
    print(json.dumps({"insight_id": insight_id, "published": True}))


if __name__ == "__main__":
    main()
