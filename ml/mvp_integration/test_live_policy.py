"""Protect the user's reset boundary and reserved interactive requests."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from ml.mvp_integration import live_policy


@pytest.fixture
def policy(tmp_path, monkeypatch):
    path = tmp_path / "policy.json"
    ledger = tmp_path / "ledger.sqlite3"
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE attempts(run_id text)")
    monkeypatch.setattr(live_policy, "POLICY_FILE", path)
    monkeypatch.setattr(live_policy, "LEDGER", ledger)

    def setup(count, after=False):
        path.write_text(
            json.dumps(
                {
                    "background_until": (
                        datetime.now(UTC) + timedelta(hours=-1 if after else 1)
                    ).isoformat(),
                    "max_total_requests": 72,
                    "background_reserve_requests": 12,
                }
            )
        )
        with sqlite3.connect(ledger) as db:
            db.execute("DELETE FROM attempts")
            db.executemany(
                "INSERT INTO attempts VALUES(?)", [("autonomous-mvp-20261025",)] * count
            )

    return path, ledger, setup


def test_background_stops_with_reserved_user_budget(policy):
    _, _, setup = policy
    setup(59)
    assert live_policy.background_open()
    setup(60)
    assert not live_policy.background_open()


def test_background_stops_at_gateway_reset(policy):
    _, _, setup = policy
    setup(1, after=True)
    assert not live_policy.background_open()


def test_post_reset_user_limit_survives_repeated_checks(policy):
    path, ledger, setup = policy
    setup(30, after=True)
    live_policy.check_user_generation()
    assert json.loads(path.read_text())["post_reset_start_used"] == 30
    with sqlite3.connect(ledger) as db:
        db.executemany(
            "INSERT INTO attempts VALUES(?)", [("autonomous-mvp-20261025",)] * 6
        )
    with pytest.raises(ValueError, match="post_reset_generation_limit"):
        live_policy.check_user_generation()
    assert live_policy.effective_remaining(72) == 0
    assert json.loads(path.read_text())["post_reset_start_used"] == 30
