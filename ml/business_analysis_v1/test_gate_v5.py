"""Saved real Analyst drafts + adversarial provenance mutations, all offline."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from ml.semantic_feed_v1.personalized import analyst_context
from ml.semantic_feed_v1.semantic import fingerprint
from ml.semantic_feed_v1.semantic_validation_v2 import validate_result_v2

from .contracts import DraftV2
from .engine import input_fingerprint, verify
from .gate_v5 import build_saved_overlay, verify_v5

ROOT = Path(__file__).resolve().parents[2]
SAVED = json.loads(Path(__file__).with_name("fixtures").joinpath("gate5-saved.json").read_text())["cases"]
SEMANTIC = json.loads((ROOT / "ml/semantic_feed_v1/validation-v2-fixtures.json").read_text())["cases"]
PROFILES = {
    row["company_id"]: row
    for line in (ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl").read_text().splitlines()
    if (row := json.loads(line))
}


def saved_case(saved):
    case = next(c for c in SEMANTIC if c["case_id"] == saved["source_case_id"] and c["reasoning_effort"] == "high")
    # Reconstituted test trace: not an assertion of the original paid request ID.
    identity = {"context": case["context"]}
    trace = {
        "identity": identity, "cache_key": fingerprint(identity),
        "context": case["context"], "raw_response": case["raw_response"],
        "raw_fingerprint": case["raw_fingerprint"], "result": None,
        "error": "unsupported semantic bridge",
    }
    result = validate_result_v2(case["raw_response"], case["context"])["result"]
    context = analyst_context(trace, result, "cfo")
    assert input_fingerprint(context) == saved["context_fingerprint"]
    return context, DraftV2.model_validate(saved["draft"]), deepcopy(PROFILES[saved["company_id"]]), trace


@pytest.mark.parametrize("saved", SAVED, ids=lambda x: x["company_id"])
def test_actual_saved_drafts_replay_without_rewriting(saved):
    context, draft, profile, trace = saved_case(saved)
    before = deepcopy((context.model_dump(), draft.model_dump(), profile, trace))
    old = verify(context, draft)
    assert [f.code for f in old] == ["numeric_inference", "numeric_inference", "missing_personalization"]
    overlay = build_saved_overlay(context, draft)
    assert len(overlay.company_ranges) == 2
    assert overlay.background[0].display_label == "Общий фон — не персональный риск компании"
    assert verify_v5(context, draft, profile=profile, overlay=overlay, semantic_trace=trace) == []
    assert (context.model_dump(), draft.model_dump(), profile, trace) == before
    assert verify(context, draft) == old


@pytest.mark.parametrize("mutation", [
    "wrong_profile", "wrong_context_company", "wrong_value", "wrong_unit",
    "wrong_source_sha", "wrong_row", "wrong_column", "wrong_provenance_kind",
    "uncited_feature", "uncited_evidence", "changed_range", "exact_count",
    "money_effect", "extra_number", "second_uncited_occurrence", "other_unit",
    "numeric_metadata_company_effect", "computed_effect", "stale_overlay",
])
def test_numeric_evidence_fails_closed(mutation):
    context, draft, profile, trace = saved_case(SAVED[0])
    claim = draft.personalized_conclusions[0]
    feature = context.company_features[0]
    if mutation == "wrong_profile":
        profile["company_id"] = "U_other"
    elif mutation == "wrong_context_company":
        context.company_id = "U_other"
    elif mutation == "wrong_value":
        profile["raw"]["AMOUNT_WORKERS_FNS_GRADATION"] = "16-100"
    elif mutation == "wrong_unit":
        profile["raw"]["AMOUNT_WORKERS_FNS_GRADATION"] = "101-250 рублей"
    elif mutation.startswith("wrong_source"):
        feature.source["sha256"] = "0" * 64
    elif mutation == "wrong_row":
        feature.source["source_row"] += 1
    elif mutation == "wrong_column":
        feature.source["column"] = "REVENUE_COMPANY"
    elif mutation == "wrong_provenance_kind":
        feature.source["kind"] = "inferred"
    elif mutation == "uncited_feature":
        claim.feature_ids = claim.feature_ids[1:]
    elif mutation == "uncited_evidence":
        claim.evidence_ids.remove(feature.id)
    elif mutation == "changed_range":
        claim.text = claim.text.replace("101–250", "101–251")
    elif mutation == "exact_count":
        claim.text = claim.text.replace("градации 101–250 работников", "численностью 250 работников")
    elif mutation == "other_unit":
        claim.text = claim.text.replace("101–250 работников", "101–250 рублей")
    elif mutation == "money_effect":
        claim.text += " Компания потеряет 15 млн рублей."
    elif mutation == "extra_number":
        claim.text += " Расходы вырастут на 101%."
    elif mutation == "second_uncited_occurrence":
        claim.text += " И ещё 101–250."
    elif mutation == "numeric_metadata_company_effect":
        claim.source_numbers = [{"kind": "company_effect", "value": "101", "evidence_id": feature.id, "source_quote": feature.text, "mention": "101–250", "occurrence": 0}]
        draft = DraftV2.model_validate(draft.model_dump())
    elif mutation == "computed_effect":
        claim.text += " ФОТ равен 250 * 35000 = 8750000 рублей."
    overlay = build_saved_overlay(context, draft)
    if mutation == "stale_overlay":
        claim.text += " Изменённый текст."
    findings = verify_v5(context, draft, profile=profile, overlay=overlay, semantic_trace=trace)
    assert any(f.code in ("numeric_inference", "invalid_company_numeric_provenance", "overlay_identity_mismatch") for f in findings)


@pytest.mark.parametrize("mutation", ["no_trace", "thematic", "foreign_context", "no_background_mark", "personal_risk", "wrong_modality", "unreviewed_wording"])
def test_background_cannot_supply_missing_principal_exposure(mutation):
    context, draft, profile, trace = saved_case(SAVED[0])
    if mutation == "no_trace":
        trace = None
    elif mutation == "thematic":
        trace["raw_response"] = trace["raw_response"].replace('"supported_conditional"', '"thematic"')
    elif mutation == "foreign_context":
        context.role = "ceo"
        context.hypotheses = ["Unproved business link"]
    elif mutation == "personal_risk":
        draft.risks[1].text = "Компания потеряет клиентов и прибыль."
    elif mutation == "wrong_modality":
        context.facts[0].assertion_status = "announced"
    elif mutation == "unreviewed_wording":
        draft.risks[1].text += " Дополнительный неподтверждённый риск."
    overlay = build_saved_overlay(context, draft)
    if mutation == "no_background_mark":
        overlay.background = []
    findings = verify_v5(context, draft, profile=profile, overlay=overlay, semantic_trace=trace)
    assert any(f.code == "missing_personalization" for f in findings)
