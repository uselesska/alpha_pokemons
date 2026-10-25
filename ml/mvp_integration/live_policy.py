"""Background work ends at the confirmed Gateway reset; user budget is reserved."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

from ml.event_corpus_v1.locking import writer_lock
from ml.fulltext_recommendations.inference import LEDGER, ROOT

POLICY_FILE = ROOT / ".scratch/mvp-integration/live-policy.json"


def used_calls():
    with sqlite3.connect(LEDGER.resolve().as_uri() + "?mode=ro", uri=True) as db:
        return db.execute(
            "SELECT count(*) FROM attempts WHERE run_id='autonomous-mvp-20261025'"
        ).fetchone()[0]


def effective_remaining(default_cap):
    used = used_calls()
    left = max(0, default_cap - used)
    if POLICY_FILE.exists():
        policy = json.loads(POLICY_FILE.read_text())
        if datetime.now(UTC) >= datetime.fromisoformat(policy["background_until"]):
            left = min(
                left, max(0, policy.get("post_reset_start_used", used) + 6 - used)
            )
    return left


def check_user_generation():
    if not POLICY_FILE.exists():
        return
    with writer_lock(POLICY_FILE.with_suffix(".guard")):
        policy = json.loads(POLICY_FILE.read_text())
        if datetime.now(UTC) < datetime.fromisoformat(policy["background_until"]):
            return
        used = used_calls()
        if "post_reset_start_used" not in policy:
            policy["post_reset_start_used"] = used
            POLICY_FILE.write_text(json.dumps(policy, indent=2))
        if used - policy["post_reset_start_used"] >= 6:
            raise ValueError("post_reset_generation_limit")


def background_open():
    path = POLICY_FILE
    if not path.exists():
        return False
    policy = json.loads(path.read_text())
    # Leave time for one in-flight request to finish before the budget epoch.
    if datetime.now(UTC) >= datetime.fromisoformat(
        policy["background_until"]
    ) - timedelta(minutes=5):
        return False
    with sqlite3.connect(LEDGER.resolve().as_uri() + "?mode=ro", uri=True) as db:
        used = db.execute(
            "SELECT count(*) FROM attempts WHERE run_id='autonomous-mvp-20261025'"
        ).fetchone()[0]
    return used < policy["max_total_requests"] - policy["background_reserve_requests"]
