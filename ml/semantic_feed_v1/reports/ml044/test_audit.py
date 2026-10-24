"""Regression checks for read-only replay against the restored research archive."""

import pytest

from ml.semantic_feed_v1.reports.ml044.audit import (
    CONTINUATION,
    ROOT,
    audit,
    restored_path,
    sha,
)


def test_windows_artifact_references_are_portable_and_contained():
    assert (
        restored_path(r"ml\.scratch\example.json") == ROOT / "ml/.scratch/example.json"
    )
    with pytest.raises(ValueError, match="escapes"):
        restored_path("../outside.json")


@pytest.mark.skipif(not CONTINUATION.is_dir(), reason="local research archive absent")
def test_paid_archive_replays_without_mutating_inputs():
    report = audit()
    assert report["inputs"]["news"] == 727
    assert report["inputs"]["profiles"] == 115
    assert report["inputs"]["events"] == 424
    assert report["inputs"]["raw_errors"] == []
    assert report["discovery_replay"]["pairs"] == 4443
    assert report["discovery_replay"]["unique_events"] == 113
    assert report["economic_saved_replay"]["accepted"] == 294
    assert report["cache"]["entries"] == 60
    assert report["cache"]["integrity_errors"] == []
    assert report["cache"]["current_input_context_hash_errors"] == []
    assert report["cache"]["physical_cache_link_errors"] == []
    assert report["ledger"]["continuation_link_errors"] == []
    assert report["continuation_telemetry"]["reserved_attempt_ids_without_result"] == []
    assert report["holdout"]["validated_decisions"] == {
        "thematic_needs_evidence": 4,
        "no_match": 6,
        "verification_unavailable": 2,
    }
    assert report["holdout"]["frozen_pair_ids_match"]
    assert report["holdout"]["freeze_matches"]
    assert report["holdout"]["original_prompt_fingerprint_matches"]
    assert report["holdout"]["original_schema_fingerprint_matches"]
    assert report["holdout"]["original_semantic_code_fingerprint_matches"]
    for name, expected in report["protected_file_sha256"].items():
        assert sha(ROOT / name) == expected


@pytest.mark.skipif(not CONTINUATION.is_dir(), reason="local research archive absent")
def test_frozen_v2_preserves_holdout_nonacceptance_and_real_reference_failures():
    from ml.semantic_feed_v1.reports.ml044.replay_holdout_v2 import replay

    report = replay()
    assert len(report["pairs"]) == 12
    assert report["before"] == report["after"]
    assert report["changed_pairs"] == []
    assert report["after"]["verification_unavailable"] == 2
    assert not ({"direct", "supported_conditional"} & report["after"].keys())
