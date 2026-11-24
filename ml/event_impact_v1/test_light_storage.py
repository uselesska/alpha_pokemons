"""Durability and dispatch safety using local PostgreSQL + MockTransport, never paid I/O."""

import copy
import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from psycopg.conninfo import conninfo_to_dict

from ml.event_impact_v1 import storage
from ml.event_impact_v1.contracts import CorpusEvent
from ml.event_impact_v1.light.engine import request_for
from ml.event_impact_v1.light.gateway import LiveGateway
from ml.event_impact_v1.light.journal import Journal, LightBlocked, LivePolicy
from ml.event_impact_v1.light.runner import Replay, analyze
from ml.event_impact_v1.test_light import gas_event, proposal


@pytest.fixture
def journal():
    dsn = os.environ.get("EVENT_IMPACT_TEST_DSN")
    if not dsn:
        pytest.skip("isolated PostgreSQL not configured")
    info = conninfo_to_dict(dsn)
    assert info.get("host") == "127.0.0.1" and info.get("port") == "55475"
    db = storage.connect(dsn, readonly=False)
    storage.migrate(db)
    journal = Journal(db)
    journal.migrate()
    db.execute(
        "TRUNCATE event_impact.light_results,event_impact.combined_results,event_impact.light_requests,event_impact.light_authorizations"
    )
    yield journal
    db.close()


def policy(**changes):
    return replace(
        LivePolicy(
            authorization_id="offline-mocked-authorization",
            deadline=datetime.now(UTC) + timedelta(minutes=5),
            max_attempts=2,
            rub_limit=Decimal(10),
            input_rub_per_million=Decimal(1),
            output_rub_per_million=Decimal(1),
            pricing_evidence="OFFLINE TEST PRICES ONLY, NOT A REAL TARIFF",
            model="google/gemma-4-26b-a4b-it",
            provider_id="https://example.org/v1",
        ),
        **changes,
    )


def live_request(event=None, **kw):
    return request_for(
        event or gas_event(), mode="live", provider_id="https://example.org/v1", **kw
    )


def test_replay_is_durable_and_cannot_fill_live_cache(journal):
    event = gas_event()
    request = request_for(event)
    data = {"hypotheses": [proposal(event)], "information_gaps": []}
    before = journal.db.execute(
        "SELECT * FROM event_impact.discovery_results ORDER BY artifact_id"
    ).fetchall()
    replay = Replay(
        [{"request_key": request["request_key"], "response": data}], journal=journal
    )
    _rules, light, combined = analyze(event, infer=replay)
    journal.save_results(light, combined)
    journal.save_results(light, combined)
    assert journal.cached(request) == data
    assert (
        journal.db.execute(
            "SELECT count(*) AS n FROM event_impact.light_requests"
        ).fetchone()["n"]
        == 1
    )
    assert (
        journal.db.execute(
            "SELECT count(*) AS n FROM event_impact.combined_results"
        ).fetchone()["n"]
        == 1
    )
    assert (
        journal.db.execute(
            "SELECT * FROM event_impact.discovery_results ORDER BY artifact_id"
        ).fetchall()
        == before
    )
    with pytest.raises(ValueError, match="live_cache"):
        journal.replay(live_request(event), data)
    with pytest.raises(ValueError, match="response_changed"):
        journal.replay(request, {"hypotheses": [], "information_gaps": []})


def test_reservation_limits_recovery_and_late_known_response(journal):
    request = live_request()
    p = policy(max_attempts=1)
    assert journal.reserve(request, p, Decimal(1), 30) is None
    with pytest.raises(LightBlocked, match="inflight"):
        journal.reserve(request, p, Decimal(1), 30)
    journal.db.execute(
        "UPDATE event_impact.light_requests SET reserved_until=now()-interval '1 second'"
    )
    with pytest.raises(LightBlocked, match="unknown_spent"):
        journal.reserve(request, p, Decimal(1), 30)
    assert (
        journal.db.execute("SELECT status FROM event_impact.light_requests").fetchone()[
            "status"
        ]
        == "unknown_spent"
    )
    # A late original response can reconcile the unknown attempt, with no new dispatch.
    journal.complete(request, {"saved": True}, {})
    assert journal.reserve(request, p, Decimal(1), 30) == {"saved": True}
    second = live_request(max_tokens=2048)
    with pytest.raises(LightBlocked, match="attempt_limit"):
        journal.reserve(second, p, Decimal(1), 30)
    with pytest.raises(LightBlocked, match="policy_changed"):
        journal.reserve(second, replace(p, max_attempts=9), Decimal(1), 30)


def test_money_deadline_model_guard(journal):
    request = live_request()
    with pytest.raises(LightBlocked, match="rub_limit"):
        journal.reserve(request, policy(rub_limit=Decimal("0.5")), Decimal(1), 30)
    with pytest.raises(LightBlocked, match="deadline"):
        journal.reserve(
            request,
            policy(deadline=datetime.now(UTC) - timedelta(seconds=1)),
            Decimal(1),
            30,
        )
    with pytest.raises(ValueError, match="model_or_provider"):
        journal.reserve(request, policy(model="unapproved-model"), Decimal(1), 30)
    assert (
        journal.db.execute(
            "SELECT count(*) AS n FROM event_impact.light_requests"
        ).fetchone()["n"]
        == 0
    )


def test_mocked_gateway_dispatches_once_and_response_is_reused_for_reprint(
    journal, tmp_path
):
    event = gas_event()
    request = live_request(event)
    calls = []
    data = {"hypotheses": [proposal(event)], "information_gaps": []}
    key = tmp_path / "key"
    key.write_text("offline-fake-key")

    def handler(req):
        calls.append(req)
        assert (
            journal.db.execute(
                "SELECT status FROM event_impact.light_requests"
            ).fetchone()["status"]
            == "reserved"
        )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "stop", "message": {"content": json.dumps(data)}}
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 30},
            },
        )

    gateway = LiveGateway(
        journal,
        base_url="https://example.org/v1",
        key_file=key,
        policy=policy(),
        enabled=True,
        transport=httpx.MockTransport(handler),
    )
    first = gateway(request)
    second = gateway(request)
    assert first.dispatched and not second.dispatched and len(calls) == 1
    raw = event.model_dump()
    extra = copy.deepcopy(raw["source_refs"][0])
    extra["news_version_id"] = 2
    extra["source"]["url"] = "https://example.org/reprint"
    raw["source_refs"].append(extra)
    updated = CorpusEvent.model_validate(raw)
    assert not gateway(live_request(updated)).dispatched and len(calls) == 1
    assert first.response == second.response


def test_timeout_is_unknown_and_never_paid_retried(journal, tmp_path):
    event = gas_event()
    request = live_request(event)
    key = tmp_path / "key"
    key.write_text("offline-key")
    calls = []

    def timeout(req):
        calls.append(req)
        raise httpx.ReadTimeout("mock timeout")

    gateway = LiveGateway(
        journal,
        base_url="https://example.org/v1",
        key_file=key,
        policy=policy(),
        enabled=True,
        transport=httpx.MockTransport(timeout),
    )
    _, failed, combined = analyze(
        event, infer=gateway, mode="live", provider_id="https://example.org/v1"
    )
    assert (
        failed.status == "failed"
        and combined.coverage == "rules_only"
        and combined.hypotheses
    )
    with pytest.raises(LightBlocked, match="unknown_spent"):
        gateway(request)
    assert len(calls) == 1


def test_invalid_success_is_cached_without_paid_retry(journal, tmp_path):
    event = gas_event()
    live_request(event)
    key = tmp_path / "key"
    key.write_text("offline-key")
    calls = []

    def bad(req):
        calls.append(req)
        return httpx.Response(
            200,
            json={"choices": [{"finish_reason": "length", "message": {"content": ""}}]},
        )

    gateway = LiveGateway(
        journal,
        base_url="https://example.org/v1",
        key_file=key,
        policy=policy(),
        enabled=True,
        transport=httpx.MockTransport(bad),
    )
    for _ in range(2):
        _, light, combined = analyze(
            event, infer=gateway, mode="live", provider_id="https://example.org/v1"
        )
        assert light.status == "failed" and combined.coverage == "rules_only"
    assert len(calls) == 1
    assert (
        journal.db.execute("SELECT status FROM event_impact.light_requests").fetchone()[
            "status"
        ]
        == "complete"
    )
