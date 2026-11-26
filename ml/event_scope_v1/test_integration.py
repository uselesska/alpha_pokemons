"""event-discovery/4 inside the role pipeline: gating, context and validation."""

import json
from copy import deepcopy

import pytest

from ml.event_scope_v1 import discovery
from ml.fulltext_recommendations import (
    PREPARED_PIPELINE_VERSION,
    features,
    run,
    semantic_context,
    validate_semantic,
)
from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item_fixture

item = item_fixture


@pytest.fixture
def prepared(item):
    item.pipeline_version = PREPARED_PIPELINE_VERSION
    item.news.body *= 5
    return item


def names(fake):
    return [body["response_format"]["json_schema"]["name"] for body in fake.requests]


def test_rate_news_reaches_semantic_through_financing_channel(prepared):
    fake = FakeInference()
    output, trace = run(prepared, fake)
    assert output["outcome"] == "candidate"
    assert names(fake)[:3] == ["fulltext_event", "event_scope", "semantic_decision"]
    semantic = next(
        body
        for body in fake.requests
        if body["response_format"]["json_schema"]["name"] == "semantic_decision"
    )
    assert "event-discovery/4" in semantic["messages"][0]["content"]
    context = json.loads(semantic["messages"][1]["content"])
    assert context["discovery"]["primary"] == "financing"
    assert context["discovery"]["macro"] is True
    payload = output["candidate"]["ml_payload"]
    assert payload["discovery"]["version"] == discovery.VERSION
    assert trace["discovery"][0]["match"]["audience"] >= 1


def test_event_without_channel_never_reaches_semantic(prepared):
    profile = deepcopy(prepared.company_profile)
    for field in discovery.FINANCING_PRODUCTS:
        profile["raw"][field] = "0.0"
    prepared.company_profile = profile
    fake = FakeInference()
    output, trace = run(prepared, fake)
    assert output == {"outcome": "not_relevant"}
    assert "semantic_decision" not in names(fake)
    assert trace["discovery"][0]["match"] is None


def test_specific_scope_makes_activity_the_primary_channel(prepared):
    fake = FakeInference()
    fake.breadth = "sector"
    code = prepared.company_profile["raw"]["MAINOKVED_CODE"]
    fake.affected = [
        {
            "okved": code[:5],
            "role": "seller",
            "channel": "demand",
            "mechanism": "Если компания продаёт затронутый товар, меняется спрос.",
            "fact_ids": [0],
        }
    ]
    output, trace = run(prepared, fake)
    match = trace["discovery"][0]["match"]
    assert match["primary"] == "activity" and match["macro"] is False
    assert output["candidate"]["ml_payload"]["discovery"]["primary"] == "activity"


def test_accepted_bridge_must_use_a_discovered_channel(prepared):
    fake = FakeInference()
    _, trace = run(prepared, fake)
    event = trace["events"][0]
    match = trace["discovery"][0]["match"]
    observed = features(prepared.company_profile)
    context = semantic_context(prepared, event, observed, match)
    region = next(f["id"] for f in observed if f["path"] == "raw.REGION")
    raw = {
        "schema_version": "semantic-decision/1",
        **{
            k: context[k]
            for k in ("pair_id", "event_id", "company_id", "event_modality")
        },
        "decision": "supported_conditional",
        "event_evidence_refs": [context["event_facts"][0]["id"]],
        "company_feature_refs": [region],
        "economic_bridge": "Если компания работает в регионе, условия могут измениться.",
        "realization_conditions": ["Неизвестно."],
        "missing_evidence": [],
        "unsupported_premises": [],
        "short_rationale": "Регион.",
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
    }
    with pytest.raises(ValueError, match="outside_discovery"):
        validate_semantic(json.dumps(raw, ensure_ascii=False), context)
    legacy = semantic_context(prepared, event, observed)
    assert validate_semantic(json.dumps(raw, ensure_ascii=False), legacy)


def test_legacy_route_stays_selectable(prepared, monkeypatch):
    monkeypatch.setenv("ML_DISCOVERY_VERSION", "background-common/1")
    fake = FakeInference()
    run(prepared, fake)
    assert "event_scope" not in names(fake)


def test_card_from_rate_news_gets_v2_index_well_below_80(prepared):
    from ml.mvp_integration.presentation import present
    from ml.mvp_integration.scoring import ratings_for

    output, _ = run(prepared, FakeInference())
    candidate = output["candidate"]
    ratings = ratings_for(candidate)
    card = present(candidate, prepared, ratings=ratings)
    assert card["relevance"]["assessment"]["version"] == "evidence-relevance/2"
    assert card["relevance"]["score"] < 0.6
    codes = [f["code"] for f in card["relevance"]["assessment"]["factors"]]
    assert codes == ["channel", "specificity", "match", "modality", "evidence"]


def test_timeout_on_scope_is_insufficient_not_irrelevant(prepared):
    profile = deepcopy(prepared.company_profile)
    for field in discovery.FINANCING_PRODUCTS:
        profile["raw"][field] = "0.0"
    prepared.company_profile = profile

    class Timeout(FakeInference):
        def complete(self, body):
            if body["response_format"]["json_schema"]["name"] == "event_scope":
                raise ValueError("gateway_timeout")
            return super().complete(body)

    output, trace = run(prepared, Timeout())
    assert output == {"outcome": "insufficient_data"}
    assert trace["discovery"][0]["scope"]["status"] == "incomplete"


def test_card_records_the_channel_semantic_used(prepared):
    fake = FakeInference()
    fake.breadth = "sector"
    fake.affected = [
        {
            "okved": prepared.company_profile["raw"]["MAINOKVED_CODE"][:5],
            "role": "seller",
            "channel": "demand",
            "mechanism": "Если компания продаёт затронутый товар, меняется спрос.",
            "fact_ids": [0],
        }
    ]
    output, _ = run(prepared, fake)
    used = output["candidate"]["ml_payload"]["discovery"]
    # Activity was the strongest channel found, the bridge cites the loan.
    assert used["primary"] == "activity"
    assert used["used_channel"] == "financing" and used["used_macro"] is True


def test_okved_next_to_a_loan_does_not_turn_a_rate_quote_into_activity(prepared):
    """Fact 0 opens the activity channel, the rate fact opens financing."""
    fake = FakeInference()
    fake.breadth = "sector"
    fake.affected = [
        {
            "okved": prepared.company_profile["raw"]["MAINOKVED_CODE"][:5],
            "role": "seller",
            "channel": "demand",
            "mechanism": "Если компания продаёт затронутый товар, меняется спрос.",
            "fact_ids": [0],
        }
    ]
    _, trace = run(prepared, fake)
    event = trace["events"][0]
    match = trace["discovery"][0]["match"]
    activity = next(c for c in match["channels"] if c["kind"] == "activity")
    financing = next(c for c in match["channels"] if c["kind"] == "financing")
    # Pretend the activity rests on a different fact than the rate.
    activity["event_fact_ids"] = ["news:other:fact:9"]
    observed = features(prepared.company_profile)
    context = semantic_context(prepared, event, observed, match)
    code = next(f["id"] for f in observed if f["path"] == "raw.MAINOKVED_CODE")
    loan = financing["feature_refs"][0]
    base = {
        "schema_version": "semantic-decision/1",
        **{
            k: context[k]
            for k in ("pair_id", "event_id", "company_id", "event_modality")
        },
        "decision": "supported_conditional",
        "event_evidence_refs": [financing["event_fact_ids"][0]],
        "economic_bridge": "Если условия кредита пересмотрят, стоимость финансирования изменится.",
        "realization_conditions": ["Условия договоров неизвестны."],
        "missing_evidence": [],
        "unsupported_premises": [],
        "short_rationale": "Кредит.",
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
    }
    from ml.fulltext_recommendations import used_discovery

    for refs in ([loan], [code, loan]):
        validation = validate_semantic(
            json.dumps({**base, "company_feature_refs": refs}, ensure_ascii=False),
            context,
        )
        used = used_discovery(match, validation["result"])
        assert used["used_channel"] == "financing" and used["used_macro"] is True
    with pytest.raises(ValueError, match="outside_discovery"):
        validate_semantic(
            json.dumps({**base, "company_feature_refs": [code]}, ensure_ascii=False),
            context,
        )


def test_unusable_scope_answer_is_insufficient_not_irrelevant(prepared):
    profile = deepcopy(prepared.company_profile)
    for field in discovery.FINANCING_PRODUCTS:
        profile["raw"][field] = "0.0"
    prepared.company_profile = profile

    class Broken(FakeInference):
        def complete(self, body):
            if body["response_format"]["json_schema"]["name"] == "event_scope":
                return "{not json"
            return super().complete(body)

    output, trace = run(prepared, Broken())
    assert trace["discovery"][0]["scope"]["status"] == "fallback"
    assert output == {"outcome": "insufficient_data"}


def test_direct_on_an_unconfirmed_region_is_rejected(prepared):
    fake = FakeInference()
    fake.breadth = "sector"
    fake.affected = [
        {
            "okved": prepared.company_profile["raw"]["MAINOKVED_CODE"][:5],
            "role": "regulated_subject",
            "channel": "regulation",
            "mechanism": "Если компания работает в Казани, ей нужно выполнять норму.",
            "fact_ids": [0],
        }
    ]
    _, trace = run(prepared, fake)
    event = trace["events"][0]
    match = deepcopy(trace["discovery"][0]["match"])
    activity = next(c for c in match["channels"] if c["kind"] == "activity")
    activity["geography"] = "unconfirmed"
    observed = features(prepared.company_profile)
    context = semantic_context(prepared, event, observed, match)
    code = next(f["id"] for f in observed if f["path"] == "raw.MAINOKVED_CODE")
    raw = {
        "schema_version": "semantic-decision/1",
        **{
            k: context[k]
            for k in ("pair_id", "event_id", "company_id", "event_modality")
        },
        "decision": "direct",
        "event_evidence_refs": [activity["event_fact_ids"][0]],
        "company_feature_refs": [code],
        "economic_bridge": "Компания обязана выполнять казанскую норму.",
        "realization_conditions": [],
        "missing_evidence": [],
        "unsupported_premises": [],
        "short_rationale": "Норма для её вида деятельности.",
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
    }
    with pytest.raises(ValueError, match="direct_with_unconfirmed_channel"):
        validate_semantic(json.dumps(raw, ensure_ascii=False), context)


def test_bank_view_with_a_second_document_is_a_gate_finding(prepared):
    class ExtraReference(FakeInference):
        def complete(self, body):
            raw = super().complete(body)
            name = body["response_format"]["json_schema"]["name"]
            if name in ("fulltext_event", "semantic_decision", "critic", "event_scope"):
                return raw
            data = json.loads(body["messages"][1]["content"])
            banks = data["context"]["bank_position"]
            if not banks:
                return raw
            draft = json.loads(raw)
            draft["bank_view"] = [
                {
                    "text": banks[0]["text"],
                    "evidence_ids": [banks[0]["id"], "alfa:other_review#p1"],
                    "feature_ids": [],
                    "status": "supported",
                    "assertion_status": banks[0]["assertion_status"],
                }
            ]
            return json.dumps(draft, ensure_ascii=False)

    output, trace = run(prepared, ExtraReference())
    analyses = [a for a in trace["analyses"] if a["context"]["bank_position"]]
    assert analyses, "the key-rate news must retrieve a committed bank excerpt"
    codes = {f["code"] for f in analyses[0]["findings"]}
    assert "bank_view_extra_reference" in codes
    assert output["outcome"] != "candidate"
