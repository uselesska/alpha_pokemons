import json
from pathlib import Path

import pytest
from radar_ai.schemas import Insight

from ml.company_event_matching_v1.matching import load_profiles
from ml.integration_v1.package import digest, export_package

EXAMPLES = Path("ml/integration_v1/fixtures")


def test_line_endings_do_not_change_package(tmp_path):
    candidates = tmp_path / "candidates.jsonl"
    events = tmp_path / "events.jsonl"
    for target in [candidates, events]:
        original = EXAMPLES / target.name
        target.write_bytes(
            original.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        )
        assert digest(target) == digest(original)
    assert export_package(candidates, events) == export_package(
        EXAMPLES / "candidates.jsonl", EXAMPLES / "events.jsonl"
    )


def test_real_package_preserves_candidates():
    source = EXAMPLES / "candidates.jsonl"
    result = export_package(source, EXAMPLES / "events.jsonl")
    assert len(result["candidates"]) == 12
    assert result["manifest"]["publishable_insights"] == 0
    assert result["manifest"]["provenance_counts"] == {
        "saved_extraction": 3,
        "offline_baseline": 9,
    }
    original = [json.loads(s) for s in source.read_text(encoding="utf-8").splitlines()]
    assert result["candidates"] == original
    assert all(not r["insight_valid"] for r in result["compatibility"])
    assert all("impact" in r["missing_required"] for r in result["compatibility"])
    assert result == json.loads((EXAMPLES / "package.json").read_text(encoding="utf-8"))
    assert result["manifest"]["company_ids"] == ["U_102920", "U_10529", "U_105459"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("company_id", "U_9000001"),
        ("provenance", "offline_baseline"),
        ("score", 100),
        ("hypothesis", "guaranteed profit"),
        ("sources", []),
        ("matched_features", []),
        ("verification_status", "confirmed"),
    ],
)
def test_reject_tampered_candidates(tmp_path, field, value):
    card = json.loads(
        (EXAMPLES / "candidates.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    card[field] = value
    path = tmp_path / "input.jsonl"
    path.write_text(json.dumps(card), encoding="utf-8")
    with pytest.raises((ValueError, KeyError)):
        export_package(path, EXAMPLES / "events.jsonl")


def test_reject_duplicates(tmp_path):
    line = (EXAMPLES / "candidates.jsonl").read_text(encoding="utf-8").splitlines()[0]
    path = tmp_path / "duplicate.jsonl"
    path.write_text(line + "\n" + line + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        export_package(path, EXAMPLES / "events.jsonl")


def test_existing_insight_fixtures_are_valid_and_ids_disjoint():
    ml_ids = {
        p["company_id"]
        for p in load_profiles(
            Path("ml/company_profiles_v1/results/company_profiles.jsonl")
        )
    }
    fixtures = sorted(Path("contracts/fixtures/insights").glob("*.json"))
    assert len(fixtures) == 8
    for path in fixtures:
        card = Insight.model_validate_json(path.read_text(encoding="utf-8"))
        assert card.company_id not in ml_ids
