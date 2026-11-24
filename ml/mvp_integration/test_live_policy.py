"""Budget from env: background leaves a reserve for users; no LLM, no generation."""

import sqlite3

import pytest

from ml.mvp_integration import gateway, live_policy


@pytest.fixture
def policy(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.sqlite3"
    with sqlite3.connect(ledger) as db:
        db.execute("CREATE TABLE attempts(run_id text, status text DEFAULT 'ok')")
    monkeypatch.setattr(live_policy, "LEDGER", ledger)
    monkeypatch.setenv("LLM_BASE_URL", "http://gateway.test/v1")
    monkeypatch.setenv("LLM_API_KEY", "test-only")
    monkeypatch.setenv("ML_RUN_ID", "test-run")
    monkeypatch.setenv("ML_MAX_LIVE_REQUESTS", "72")
    monkeypatch.setenv("ML_BACKGROUND_RESERVE", "12")

    def setup(count, run="test-run"):
        with sqlite3.connect(ledger) as db:
            db.execute("DELETE FROM attempts")
            db.executemany("INSERT INTO attempts(run_id) VALUES(?)", [(run,)] * count)

    return setup


def test_background_stops_with_reserved_user_budget(policy):
    policy(59)
    assert live_policy.background_open()
    policy(60)
    assert not live_policy.background_open()


def test_user_generation_stops_at_cap_of_this_run_only(policy):
    policy(71)
    live_policy.check_user_generation()
    assert live_policy.effective_remaining() == 1
    policy(72)
    with pytest.raises(ValueError, match="semantic_attempt_limit"):
        live_policy.check_user_generation()
    policy(500, run="other-run")
    assert live_policy.effective_remaining() == 72


def test_without_gateway_nothing_is_generated(policy, monkeypatch):
    policy(0)
    monkeypatch.delenv("LLM_API_KEY")
    assert not live_policy.background_open()
    assert live_policy.effective_remaining() == 0
    with pytest.raises(ValueError, match="gateway_not_configured"):
        live_policy.check_user_generation()


def test_background_can_be_switched_off(policy, monkeypatch):
    policy(0)
    monkeypatch.setenv("ML_BACKGROUND", "0")
    assert not live_policy.background_open()


def test_missing_ledger_counts_as_unused(tmp_path):
    assert gateway.used_requests(tmp_path / "absent.sqlite3") == 0


def test_deadline_overrides_an_earlier_imported_cap(policy, monkeypatch):
    policy(0)
    monkeypatch.setenv("ML_LIVE_STOP_AT", "2000-01-01T00:00:00+00:00")
    assert live_policy.effective_remaining(2147483647) == 0
    assert not live_policy.background_open()
    with pytest.raises(ValueError, match="semantic_attempt_limit"):
        live_policy.check_user_generation()
