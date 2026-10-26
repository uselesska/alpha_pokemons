"""Diagnostics describe the actual blocking stage, never invent a Gate failure."""

import pytest

from ml.fulltext_recommendations.diagnose import diagnose


def test_semantic_abstention_never_blames_unreached_gate():
    trace = {
        "output": {"outcome": "insufficient_data"},
        "decisions": [
            {
                "error": None,
                "result": {
                    "decision": "thematic_needs_evidence",
                    "missing_evidence": ["Currency of settlement is unknown."],
                },
            }
        ],
        "analyses": [],
    }
    result = diagnose(trace)
    assert result["stage"] == "semantic_matching"
    assert result["reason_codes"] == ["thematic_needs_evidence"]
    assert result["missing_evidence"] == ["Currency of settlement is unknown."]


@pytest.mark.parametrize(
    "trace,stage,codes",
    [
        ({"output": {"outcome": "candidate"}}, "accepted_for_review", []),
        (
            {"decisions": [{"error": "semantic_validation_failed"}]},
            "validator",
            ["semantic_validation_failed"],
        ),
        (
            {"analyses": [{"findings": [{"code": "unknown_source"}]}]},
            "gate",
            ["unknown_source"],
        ),
        (
            {
                "analyses": [
                    {
                        "findings": [],
                        "critic": {
                            "decision": "revise",
                            "findings": [{"code": "unsupported_effect"}],
                        },
                    }
                ]
            },
            "critic",
            ["unsupported_effect"],
        ),
        (
            {
                "analyses": [
                    {
                        "findings": [],
                        "critic": None,
                        "draft": {"outcome": "insufficient_evidence"},
                    }
                ]
            },
            "analyst",
            ["insufficient_evidence"],
        ),
        (
            {"events": [{"status": "insufficient_data"}]},
            "event_extraction",
            ["insufficient_data"],
        ),
    ],
)
def test_stop_stage(trace, stage, codes):
    result = diagnose(trace)
    assert result["stage"] == stage
    assert result["reason_codes"] == codes
