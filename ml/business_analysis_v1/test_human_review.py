"""Human labels are mandatory; synthetic labels test plumbing, never quality."""

import json
from copy import deepcopy

import pytest

from . import human_review as review


def fixture(tmp_path):
    cases = [
        {
            "id": "H01",
            "raw": "{}",
            "gate": {"pass": True},
            "critic": {"decision": "accept_for_review", "findings": []},
        },
        {
            "id": "H02",
            "raw": "{}",
            "gate": {"pass": False},
            "critic": {"decision": "revise", "findings": [{"code": "example"}]},
        },
        {"id": "H03", "raw": "{}", "gate": {"pass": True}, "critic": None},
    ]
    labels = []
    for case in cases:
        labels.append(
            {
                "id": case["id"],
                "reviewer": "SYNTHETIC TEST ONLY",
                "independent_human": True,
                "kind": "analysis",
                "decision": "revise",
                "structural_valid": True,
                "semantic_valid": False,
                "scores": dict.fromkeys(review.SCORES, 2),
                "refusal": dict.fromkeys(review.REFUSAL),
                "chains": [],
                "numbers": [],
                "blockers": [{"type": "semantic", "detail": "Invented premise"}],
            }
        )
    labels[1].update(decision="accept_analysis", semantic_valid=True, blockers=[])
    labels[2].update(
        kind="refusal",
        decision="accept_refusal",
        semantic_valid=True,
        blockers=[],
        scores=dict.fromkeys(review.SCORES),
        refusal=dict(zip(review.REFUSAL, (True, False, False, True), strict=True)),
    )
    packet_path, key_path = tmp_path / "review.md", tmp_path / "key.json"
    text = "Frozen source\n" + "\n".join(
        f"<!-- human-review {label['id']} -->\n{review.block(label)}"
        for label in labels
    )
    packet_path.write_text(text, encoding="utf-8")
    key_path.write_text(
        json.dumps({"material_sha256": review.material_hash(text), "cases": cases}),
        encoding="utf-8",
    )
    return packet_path, key_path, labels


def update_labels(packet_path, labels):
    packet_path.write_text(
        "Frozen source\n"
        + "\n".join(
            f"<!-- human-review {label['id']} -->\n{review.block(label)}"
            for label in labels
        ),
        encoding="utf-8",
    )


def test_no_metrics_or_reveal_before_all_human_labels(tmp_path):
    packet, key, labels = fixture(tmp_path)
    labels[0]["independent_human"] = None
    update_labels(packet, labels)
    result = review.reveal(packet, key)
    assert result == {
        "status": "awaiting_human_labels",
        "pending": ["H01"],
        "metrics": None,
    }
    assert review.compare(packet, key, tmp_path / "nonexistent.json") == result


def test_blockers_cannot_be_offset_by_fourteen_points(tmp_path):
    packet, key, labels = fixture(tmp_path)
    labels[0]["decision"] = "accept_analysis"
    update_labels(packet, labels)
    with pytest.raises(ValueError, match="blockers"):
        review.reveal(packet, key)


def test_separate_analysis_refusal_and_critic_counts(tmp_path):
    packet, key, _ = fixture(tmp_path)
    stage2 = review.reveal(packet, key)
    stage2.update(reviewer="SYNTHETIC TEST ONLY", independent_human=True)
    stage2["cases"][0].update(
        critic_decision_correct=False, missed_errors=["Invented premise"]
    )
    stage2["cases"][1].update(
        critic_decision_correct=False,
        missed_errors=[],
        critic_finding_labels=["excessive"],
    )
    adjudication = tmp_path / "stage2.json"
    adjudication.write_text(json.dumps(stage2), encoding="utf-8")
    result = review.compare(packet, key, adjudication)
    assert result["metrics"] == {
        "accepted_analysis": 1,
        "justified_refusal": 1,
        "gate_false_accept": 1,
        "gate_false_reject": 1,
        "critic_true_findings": 0,
        "critic_false_findings": 0,
        "critic_excessive_findings": 1,
        "critic_missed_errors": 1,
        "critic_correct_decisions": 0,
        "critic_wrong_decisions": 2,
        "critic_not_run": 1,
    }
    packet.write_text(
        packet.read_text(encoding="utf-8").replace("Invented premise", "Changed label"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="changed after reveal"):
        review.compare(packet, key, adjudication)


@pytest.mark.parametrize(
    "mutation",
    ("duplicate", "missing", "bool_score", "source", "refusal", "numeric", "chain"),
)
def test_invalid_review_rejected(tmp_path, mutation):
    packet, key, labels = fixture(tmp_path)
    if mutation == "duplicate":
        labels.append(deepcopy(labels[0]))
    elif mutation == "missing":
        labels.pop()
    elif mutation == "bool_score":
        labels[0]["scores"]["facts"] = True
    elif mutation == "refusal":
        labels[2]["refusal"]["link_absent"] = None
    elif mutation in ("numeric", "chain"):
        frozen = review.read(key)
        frozen["cases"][0]["raw"] = json.dumps(
            {"mechanism": [{"text": "Wages rise by 35%."}]}
        )
        key.write_text(json.dumps(frozen), encoding="utf-8")
        labels[0]["chains"], labels[0]["numbers"] = review.worksheets(
            frozen["cases"][0]["raw"]
        )
        if mutation == "numeric":
            labels[0]["chains"][0] = {
                k: "conditional" if k == "applicability" else "Reviewed"
                for k in labels[0]["chains"][0]
            }
            labels[0]["chains"][0]["claim"] = "mechanism.0"
    update_labels(packet, labels)
    if mutation == "source":
        packet.write_text(
            packet.read_text(encoding="utf-8").replace(
                "Frozen source", "Altered source"
            ),
            encoding="utf-8",
        )
    with pytest.raises(ValueError):
        review.reveal(packet, key)


def test_real_packet_is_blind_exact_and_pending():
    packet = review.HERE / "HUMAN_REVIEW_PACKET_035.md"
    key = review.HERE / "SEALED_KEY_035.json"
    frozen = review.read(key)
    text = packet.read_text(encoding="utf-8")
    assert len(frozen["cases"]) == 24
    assert len({tuple(s["path"] for s in c["sources"]) for c in frozen["cases"]}) == 24
    assert all(c["raw"] in text for c in frozen["cases"])
    assert all(
        name not in text.lower()
        for name in ("gemma", "glm-", "accept_for_review", "deterministic_findings")
    )
    assert len(review.reveal(packet, key)["pending"]) == 24
    report = (review.HERE / "QUALITY_CALIBRATION_035.md").read_text(encoding="utf-8")
    assert all(
        c["raw"] in report
        for c in frozen["cases"]
        if c["id"] in ("H24", "H08", "H13", "H11", "H19", "H03")
    )
    for case in frozen["cases"]:
        for source in case["sources"]:
            assert len(source["sha256"]) == 64
            source_path = review.HERE.parent.parent / source["path"]
            if source_path.exists():
                assert review.digest(source_path) == source["sha256"]


def test_frozen_gate_results_match_engine_with_schema_defaults():
    from .engine import run

    key = review.read(review.HERE / "SEALED_KEY_035.json")
    for case in key["cases"]:
        responses = iter(
            (case["raw"], '{"findings": [], "decision": "accept_for_review"}')
        )
        try:
            trace = run(
                review.parse_context(case["context"]),
                lambda _, responses=responses: next(responses),
            )
            assert trace["deterministic_findings"] == case["gate"]["findings"]
            assert case["gate"]["pass"] == (not trace["deterministic_findings"])
        except ValueError as exc:
            assert not case["gate"]["pass"]
            assert case["gate"]["findings"][0]["code"] == type(exc).__name__


def test_numeric_audit_includes_refusal_and_annotation_only_date():
    raw = json.dumps(
        {
            "refusal": {"reason": "Workers > 251"},
            "uncertainty": ["Forecast 35% is not company growth"],
            "confirmed_facts": [
                {
                    "text": "Title without date",
                    "source_numbers": [{"value": "2026-10-21"}],
                }
            ],
        }
    )
    _, numbers = review.worksheets(raw)
    assert {n["mention"] for n in numbers} == {"251", "35%", "2026-10-21"}
    key = review.read(review.HERE / "SEALED_KEY_035.json")
    treasurer = next(
        c
        for c in key["cases"]
        if c["sources"][0]["path"].endswith("ml034-critic-final/quality-T2.json")
    )
    _, actual = review.worksheets(treasurer["raw"], treasurer["context"])
    assert any(
        n["mention"] == "2026-10-21" and "source_numbers" in n["claim"] for n in actual
    )
    assert any("context.company_features" in n["claim"] for n in actual)


def test_deleted_chain_fields_rejected(tmp_path):
    packet, key, labels = fixture(tmp_path)
    frozen = review.read(key)
    frozen["cases"][0]["raw"] = json.dumps(
        {"mechanism": [{"text": "Conditional funding channel"}]}
    )
    key.write_text(json.dumps(frozen), encoding="utf-8")
    labels[0]["chains"] = [{"claim": "mechanism.0", "applicability": "conditional"}]
    update_labels(packet, labels)
    with pytest.raises(ValueError, match="incomplete mechanism"):
        review.reveal(packet, key)


@pytest.mark.parametrize("missed", ([None], [""], [123]))
def test_blank_missed_errors_are_not_critic_metrics(tmp_path, missed):
    packet, key, _ = fixture(tmp_path)
    stage2 = review.reveal(packet, key)
    stage2.update(reviewer="SYNTHETIC TEST ONLY", independent_human=True)
    for row in stage2["cases"]:
        row.update(
            critic_decision_correct=True,
            missed_errors=missed,
            critic_finding_labels=["true"] * len(row["critic_finding_labels"]),
        )
    adjudication = tmp_path / "stage2.json"
    adjudication.write_text(json.dumps(stage2), encoding="utf-8")
    with pytest.raises(ValueError, match="missed errors explicitly"):
        review.compare(packet, key, adjudication)
