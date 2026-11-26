import os
from pathlib import Path

import pytest

from ml.business_analysis_v1.contracts import ContextV2, DraftV2
from ml.eval.gold_benchmark_v02.annotation import load_lines
from ml.eval.gold_benchmark_v02.fixtures import (
    build_fixtures,
    check_fixtures,
    write_fixtures,
)


@pytest.fixture(scope="module")
def fixtures():
    benchmark = os.environ.get("GOLD_SYNTHETIC_BENCHMARK")
    if not benchmark:
        pytest.skip(
            "set GOLD_SYNTHETIC_BENCHMARK to the Candidate 0.1 benchmark folder"
        )
    return build_fixtures(Path(benchmark))


def test_typed_synthetic_sets_pass_the_real_gate_with_expected_findings(fixtures):
    observed = check_fixtures(fixtures)
    assert observed["good"] == 16
    assert observed["gate_bad"] == 19
    assert observed["critic_only"] == 5
    assert observed["matched_gate_expectations"] == len(fixtures) == 40
    assert len({row["revision_id"] for row in observed["rows"]}) == len(fixtures)
    for row in observed["rows"]:
        assert row["critic"]["status"] == "not_started"
        assert row["cascade"]["status"] == "not_started"
        assert (row["gate_result"] == "rejected") is (row["stage"] == "gate")


def test_each_bad_fixture_changes_only_one_typed_field(fixtures):
    good = {
        fixture.id.split("_")[0]: fixture
        for fixture in fixtures
        if not fixture.mutation
    }
    for fixture in fixtures:
        assert isinstance(fixture.context, ContextV2)
        assert isinstance(fixture.draft, DraftV2)
        if fixture.mutation is None:
            continue
        baseline = good[fixture.id.split("_")[0]]
        assert fixture.context == baseline.context
        actual = fixture.draft.model_dump()
        expected = baseline.draft.model_dump()
        section, index, field = fixture.mutation.path.split(".")
        assert expected[section][int(index)][field] != fixture.mutation.replacement
        expected[section][int(index)][field] = fixture.mutation.replacement
        assert actual == expected


def test_runtime_export_preserves_opaque_identity_without_label_fields(
    fixtures, tmp_path
):
    output = tmp_path / "fixtures"
    inventory = write_fixtures(fixtures, output)
    runtime = load_lines(output / "fixtures.jsonl")
    assert len({row["fixture_id"] for row in runtime}) == len(fixtures)
    assert {row["fixture_id"] for row in runtime} == {
        row["runtime_fixture_id"] for row in inventory["rows"]
    }
    assert all(
        set(row) == {"fixture_id", "fixture_version", "revision_id", "context", "draft"}
        and row["fixture_id"].startswith("fx-")
        for row in runtime
    )
