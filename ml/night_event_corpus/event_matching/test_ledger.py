import pytest

from ml.night_event_corpus.event_matching.ledger import ReviewLedger
from ml.night_event_corpus.event_matching.review import ReviewError


def test_reservation_survives_timeout_and_does_not_repeat(tmp_path):
    calls = []

    def fail(request):
        calls.append(request)
        raise ReviewError("read_timeout")

    args = {
        "max_attempts": 2,
        "budget": "1",
        "prices": {
            "currency": "USD",
            "models": {"m": {"input_per_million": 2, "output_per_million": 3}},
        },
    }
    file = tmp_path / "ledger.db"
    request = {"model": "m", "messages": [], "max_tokens": 20}
    ledger = ReviewLedger(file, fail, **args)
    with pytest.raises(ReviewError, match="read_timeout"):
        ledger(request)
    ledger.close()
    ledger = ReviewLedger(file, fail, **args)
    with pytest.raises(ReviewError, match="unknown_spent_cached"):
        ledger(request)
    assert len(calls) == 1
    assert ledger.summary()["unknown_spent"] == 1
    ledger.close()


def test_cached_response_without_cost_remains_unknown(tmp_path):
    request = {"model": "m", "messages": [], "max_tokens": 20}
    ledger = ReviewLedger(
        tmp_path / "ledger.db",
        lambda _: {"usage": {"total_tokens": 12}},
        max_attempts=1,
        budget="1",
        prices={
            "currency": "USD",
            "models": {"m": {"input_per_million": 2, "output_per_million": 3}},
        },
    )
    assert ledger(request) == ledger(request)
    assert ledger.summary()["unreported_cost"] == 1
    assert ledger.summary()["unknown_spent"] == 1
    assert ledger.summary()["reported_cost_without_currency"] is None
    ledger.close()


def test_uncapped_run_keeps_attempt_limit_and_cost_uncertainty(tmp_path):
    request = {"model": "m", "messages": [], "max_tokens": 20}
    ledger = ReviewLedger(
        tmp_path / "uncapped.db",
        lambda _: {"usage": {"cost": "0.025"}},
        max_attempts=1,
        budget=None,
        prices=None,
    )
    try:
        assert ledger(request) == ledger(request)
        with pytest.raises(ReviewError, match="attempt_limit"):
            ledger(dict(request, max_tokens=50))
        summary = ledger.summary()
        assert summary["attempts"] == 1
        assert summary["currency"] is None
        assert summary["reserved_upper_bound"] is None
        assert summary["reported_cost_without_currency"] == "0.025"
    finally:
        ledger.close()
