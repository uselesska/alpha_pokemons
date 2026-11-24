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
