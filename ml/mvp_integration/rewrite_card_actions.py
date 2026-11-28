"""Dry-run or atomically update current published card actions, with a rollback record."""

import argparse
from collections import Counter
import json
import os

import psycopg
from psycopg.types.json import Jsonb

from ml.business_analysis_v1.action_statements import action_statement


def rewrite(actions):
    updated, rules, skipped = [], Counter(), Counter()
    for action in actions:
        if action.get("action_type") == "question":
            text, rule = action_statement(action["text"])
            if text is not None:
                action = {**action, "text": text, "action_type": "step"}
                rules[rule] += 1
            else:
                skipped[" ".join(action["text"].casefold().split()[:3])] += 1
        updated.append(action)
    return updated, rules, skipped


def run(conn, batch, *, apply=False):
    if not apply:
        conn.execute("SET TRANSACTION READ ONLY")
    else:
        conn.execute("SET LOCAL lock_timeout = '5s'")
        conn.execute("""CREATE TABLE IF NOT EXISTS insight_action_edits (
            batch text NOT NULL,
            insight_id text NOT NULL,
            old_actions jsonb NOT NULL,
            new_actions jsonb NOT NULL,
            edited_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (batch, insight_id)
        )""")
        if conn.execute("SELECT 1 FROM insight_action_edits WHERE batch=%s LIMIT 1", (batch,)).fetchone():
            raise ValueError("batch already applied")
    rows = conn.execute(
        """SELECT i.id, i.card->'actions'
           FROM insights i
           WHERE i.status='published' AND EXISTS
               (SELECT 1 FROM current_insights c WHERE c.id=i.id)
           ORDER BY i.id""" + (" FOR UPDATE OF i" if apply else "")
    ).fetchall()
    rules, skipped = Counter(), Counter()
    changed_cards = 0
    for card_id, actions in rows:
        updated, matches, unmatched = rewrite(actions)
        rules.update(matches)
        skipped.update(unmatched)
        if updated == actions:
            continue
        changed_cards += 1
        if apply:
            conn.execute(
                "INSERT INTO insight_action_edits(batch,insight_id,old_actions,new_actions) VALUES(%s,%s,%s,%s)",
                (batch, card_id, Jsonb(actions), Jsonb(updated)),
            )
            count = conn.execute(
                """UPDATE insights SET card=jsonb_set(card,'{actions}',%s,false)
                   WHERE id=%s AND card->'actions'=%s""",
                (Jsonb(updated), card_id, Jsonb(actions)),
            ).rowcount
            if count != 1:
                raise ValueError(f"card changed during edit: {card_id}")
    return {
        "applied": apply, "batch": batch, "cards": len(rows), "changed_cards": changed_cards,
        "rewritten": rules.total(), "rules": dict(rules), "remaining": skipped.total(),
        "unmatched_patterns": skipped.most_common(15),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"]) as connection:
        result = run(connection, args.batch, apply=args.apply)
    print(json.dumps(result, ensure_ascii=False))
