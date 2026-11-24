import json

import httpx
import pytest

from ml.eval.scripts.semantic_light_ab import MODEL, run
from ml.event_impact_v1.contracts import fingerprint


def manifest():
    body = {
        "model": MODEL,
        "max_tokens": 6000,
        "messages": [{"role": "user", "content": "{}"}],
    }
    m = {
        "cases": [
            {
                "case_id": f"p{i}",
                "baseline_shortlist_reasons": [],
                "baseline": body,
                "with_light": body,
            }
            for i in range(4)
        ]
    }
    m["manifest_fingerprint"] = fingerprint(m)
    return m


@pytest.mark.parametrize("status,expected", [(503, 8), (401, 1)])
def test_bound_no_retries_and_no_same_directory_rerun(tmp_path, status, expected):
    calls = []
    key = tmp_path / "key"
    key.write_text("test-placeholder-not-a-real-key")

    def respond(request):
        calls.append(request)
        path = tmp_path / "out" / f"attempt-{len(calls)}.json"
        assert json.loads(path.read_text())["status"] == "reserved_unknown_spend"
        return httpx.Response(status, json={"error": "synthetic"})

    transport = httpx.MockTransport(respond)
    run(manifest(), tmp_path / "out", key, "test-authorization", transport=transport)
    assert len(calls) == expected
    with pytest.raises(FileExistsError):
        run(
            manifest(), tmp_path / "out", key, "test-authorization", transport=transport
        )
    assert len(calls) == expected
    summary = json.loads((tmp_path / "out/summary.json").read_text())
    assert summary["paired_outcomes"]["comparable_pairs"] == 0
    assert summary["execution_metrics"]["usage_unknown_attempts"] == expected


def test_manifest_mutation_is_rejected_before_any_dispatch(tmp_path):
    m = manifest()
    m["cases"][0]["baseline"]["max_tokens"] = 9000
    with pytest.raises(ValueError, match="integrity"):
        run(m, tmp_path / "out", tmp_path / "missing-key", "test-authorization")
    assert not (tmp_path / "out").exists()
