"""Guard the paid experiment's bounds and the historical input boundary offline."""

import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from ml.eval.scripts import run_light_pilot as pilot
from ml.eval.scripts.compare_saved_discovery import translate


def events():
    root = Path(__file__).resolve().parents[2]
    return json.loads((root / "event_impact_v1/fixtures/examples.json").read_text())[
        "records"
    ][:5]


def test_legacy_subject_is_not_silently_repaired():
    e = events()[0]
    ref = e["source_refs"][0]
    record = {
        "news": ref["source"],
        "news_input_version_id": ref["news_version_id"],
        "source_version": ref["input_hash"],
    }
    original = {
        "event_id": e["event_id"],
        "event_type": e["payload"]["category"],
        "subject": "Descriptive subject not in source",
        "assertion_status": e["payload"]["modality"],
        "facts": e["payload"]["facts"],
        "information_gaps": [],
    }
    with pytest.raises(ValidationError, match="subject_without_evidence"):
        translate(record, original)


def test_pilot_rejects_six_inputs_before_creating_journal(tmp_path):
    rows = events()
    rows.append(dict(rows[0], event_id="sixth"))
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="within_authorized_limit"):
        pilot.run(
            inputs, tmp_path / "out", tmp_path / "missing-key", "test-authorization"
        )
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("fails", [False, True])
def test_five_attempts_no_retries_and_no_rerun(tmp_path, monkeypatch, fails):
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps(events()))
    key = tmp_path / "key"
    key.write_text("test-only-placeholder")
    calls = []
    client = httpx.Client

    def respond(request):
        body = json.loads(request.content)
        calls.append(body)
        assert body["max_tokens"] == 4096
        # A durable attempt marker must already exist when network I/O starts.
        marker = tmp_path / "out" / f"attempt-{len(calls)}.json"
        assert (
            json.loads(marker.read_text())["status"]
            == "dispatch_reserved_unknown_spend"
        )
        if fails:
            raise httpx.ReadTimeout("fake timeout")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": '{"hypotheses": [], "information_gaps": []}'
                        },
                    }
                ],
                "usage": {},
            },
        )

    monkeypatch.setattr(
        pilot.httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(respond)),
    )
    pilot.run(inputs, tmp_path / "out", key, "test-authorization")
    assert len(calls) == 5
    with pytest.raises(FileExistsError):
        pilot.run(inputs, tmp_path / "out", key, "test-authorization")
    assert len(calls) == 5
    assert "test-only-placeholder" not in "".join(
        p.read_text() for p in (tmp_path / "out").glob("*.json")
    )
