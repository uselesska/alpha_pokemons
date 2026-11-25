"""Publication delegated explicitly by the user, never labeled human review.

Limited to the disposable local demo schema. Saves the old card/receipt in the
audit when replacing earlier placeholder ratings with a versioned assessment.
"""

import json
import os
from datetime import UTC, datetime

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ml.mvp_integration.cohort import ADMIN
from ml.mvp_integration.presentation import present
from ml.mvp_integration.publisher import publish
from ml.mvp_integration.review import load_candidate
from ml.mvp_integration.scoring import ratings_for
from ml.mvp_integration.smoke import OUTPUT
from ml.mvp_integration.trace_bridge import steps
from ml.semantic_feed_v1.semantic import fingerprint

POLICY = "user-delegated-local-demo/1"
AUTHORIZATION = {
    "source": "direct_user_instruction",
    "scope": "local_demo_only",
    "policy": POLICY,
    "instruction": "Публикация после автоматических проверок Gate/Critic, источников и трассы без ручной проверки (ML_AUTOPUBLISH=1).",
}


def validate_delegation(conn, review, candidate, item):
    # Automatic publication is an explicit deployment choice (ML_AUTOPUBLISH=1 in
    # docker-compose.yml); otherwise only the disposable local demo schema.
    if os.environ.get("ML_AUTOPUBLISH") != "1" and not (
        conn.execute("SELECT current_schema() AS name")
        .fetchone()["name"]
        .startswith("mvp_smoke")
    ):
        raise ValueError("delegated_publication_local_demo_only")
    if (
        review.get("authorization") != AUTHORIZATION
        or review.get("human_approved") is not False
    ):
        raise ValueError("delegated_authorization_required")
    ratings = review.get("ratings")
    if not isinstance(ratings, dict) or ratings != ratings_for(
        candidate, item if "ranking" in ratings else None
    ):
        raise ValueError("delegated_ratings_mismatch")


def receipt(candidate_id, candidate, card, ratings):
    return {
        "schema_version": "ml-delegated-review/1",
        "candidate_id": candidate_id,
        "candidate_hash": fingerprint(candidate),
        "card_hash": fingerprint(card),
        "human_approved": False,
        # The seeded administrator account (ml-seed) signs delegated publication.
        "reviewer": "usr_" + ADMIN,
        "reviewed_at": datetime.now(UTC).isoformat(),
        "ratings": ratings,
        "authorization": AUTHORIZATION,
        "checks": [
            "candidate_validation",
            "gate5",
            "critic_accept",
            "source_quotes",
            "frozen_profile",
            "trace_integrity",
            "scoring_rubric",
        ],
    }


def sync_usage(conn, card, timeline):
    previous = conn.execute(
        "SELECT prompt_tokens,completion_tokens FROM agent_traces WHERE id=%s",
        (card["trace_id"],),
    ).fetchone()
    usage = timeline[0]["proof"]["usage"]
    old_steps = conn.execute(
        "SELECT seq,name,summary,output FROM agent_trace_steps WHERE trace_id=%s ORDER BY seq",
        (card["trace_id"],),
    ).fetchall()
    desired = [
        {
            "seq": s["seq"],
            "name": s["name"],
            "summary": s["summary"],
            "output": s["proof"],
        }
        for s in timeline
    ]
    if previous == usage and old_steps == desired:
        return
    conn.execute(
        """INSERT INTO audit_events(source,kind,company_id,action,target,status,details)
        VALUES('py-ai','tool_call',%s,'verified_trace_usage_correction',%s,'ok',%s)""",
        (
            card["company_id"],
            card["id"],
            Jsonb(
                {
                    "previous_usage": previous,
                    "previous_steps": old_steps,
                    "new_usage": usage,
                    "cost_rub_status": "unknown_for_live_calls",
                }
            ),
        ),
    )
    conn.execute(
        "UPDATE agent_traces SET prompt_tokens=%s,completion_tokens=%s WHERE id=%s",
        (usage["prompt_tokens"], usage["completion_tokens"], card["trace_id"]),
    )
    for step in timeline:
        conn.execute(
            "UPDATE agent_trace_steps SET name=%s,summary=%s,output=%s WHERE trace_id=%s AND seq=%s",
            (
                step["name"],
                step["summary"],
                Jsonb(step["proof"]),
                card["trace_id"],
                step["seq"],
            ),
        )


def publish_candidate(conn, candidate_id):
    with conn.transaction():
        state = conn.execute(
            "SELECT verification_status,created_at FROM insight_candidates WHERE id=%s FOR UPDATE",
            (candidate_id,),
        ).fetchone()
        if not state or state["verification_status"] == "rejected":
            raise ValueError("candidate_not_reviewable")
        candidate, item = load_candidate(conn, candidate_id)
        ratings = ratings_for(candidate, item)
        old = None
        if state["verification_status"] == "approved":
            old = conn.execute(
                "SELECT i.card,r.receipt FROM ml_candidate_reviews r JOIN insights i ON i.id=r.insight_id WHERE r.candidate_id=%s FOR UPDATE OF r,i",
                (candidate_id,),
            ).fetchone()
            if not old:
                raise ValueError("existing_receipt_required")
        card = present(
            candidate,
            item,
            ratings=ratings,
            created_at=old["card"]["created_at"] if old else state["created_at"],
        )
        decision = receipt(candidate_id, candidate, card, ratings)
        validate_delegation(conn, decision, candidate, item)
        timeline = steps(candidate, card)
        if not old:
            return publish(conn, candidate_id, card, decision)
        sync_usage(conn, card, timeline)
        if (
            old["card"] == card
            and old["receipt"].get("schema_version") == decision["schema_version"]
        ):
            return card["id"]
        old_steps = conn.execute(
            "SELECT * FROM agent_trace_steps WHERE trace_id=%s ORDER BY seq",
            (card["trace_id"],),
        ).fetchall()
        # A correction is explicit and reversible; original prose is retained.
        conn.execute(
            """INSERT INTO audit_events(source,kind,user_id,company_id,access_role,action,target,status,details)
            VALUES('py-ai','tool_call',%s,%s,'admin','delegated_demo_reassessment',%s,'ok',%s)""",
            (
                decision["reviewer"],
                item.company_id,
                card["id"],
                Jsonb(
                    {
                        "previous_card": old["card"],
                        "previous_receipt": old["receipt"],
                        "previous_trace_steps": json.loads(
                            json.dumps(old_steps, default=str)
                        ),
                        "replacement_card_hash": fingerprint(card),
                        "authorization": AUTHORIZATION,
                    }
                ),
            ),
        )
        conn.execute(
            "UPDATE insights SET card=%s WHERE id=%s", (Jsonb(card), card["id"])
        )
        conn.execute(
            "UPDATE ml_candidate_reviews SET card_hash=%s,reviewed_at=%s,receipt=%s WHERE candidate_id=%s",
            (fingerprint(card), decision["reviewed_at"], Jsonb(decision), candidate_id),
        )
        conn.execute(
            "DELETE FROM agent_trace_steps WHERE trace_id=%s", (card["trace_id"],)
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
            "UPDATE agent_traces SET plan=%s,steps_count=%s WHERE id=%s",
            (Jsonb([s["summary"] for s in timeline]), len(timeline), card["trace_id"]),
        )
        return card["id"]


def main():
    results = []
    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row) as conn:
        rows = conn.execute(
            "SELECT id FROM insight_candidates WHERE verification_status <> 'rejected' ORDER BY id"
        ).fetchall()
        for row in rows:
            insight_id = publish_candidate(conn, row["id"])
            conn.commit()
            results.append(
                {
                    "candidate_id": row["id"],
                    "insight_id": insight_id,
                    "human_approved": False,
                }
            )
            print(json.dumps(results[-1]), flush=True)
    (OUTPUT / "delegated-publication.json").write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
