"""Calibration mutations against real gate paths."""

from .engine import build_context, verify
from .test_engine import cases, stub


def test_known_identifier_is_not_a_financial_number():
    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    draft = stub(context)
    draft.consequences[0].text += " " + context.company_features[0].id
    assert "numeric_inference" not in {f.code for f in verify(context, draft)}


import json
from copy import deepcopy

import pytest

from .contracts import DraftV2
from .engine import request, run
from .evidence import extend_context, upgrade_context


def modern():
    news, event, profile, card = next(cases())
    context = upgrade_context(build_context(news, event, card, profile, "cfo"))
    values = stub(context).model_dump()
    values.update(
        schema_version="analysis-draft/2",
        outcome="substantive_analysis",
        acknowledged_gap_ids=[g.id for g in context.gaps],
        uncertainty=["Actual exposure size is unknown."],
        refusal=None,
    )
    return context, DraftV2.model_validate(values)


@pytest.mark.parametrize(
    "text,blocked",
    [
        ("The company revenue will increase by 35%.", True),
        ("unknown:U_99999", True),
        ("U_102920999", True),
    ],
)
def test_unsupported_numbers_remain_blocked(text, blocked):
    context, draft = modern()
    draft.consequences[0].text = text
    assert ("numeric_inference" in {f.code for f in verify(context, draft)}) == blocked


def test_cited_source_numbers_are_not_new_company_effects():
    context, draft = modern()
    draft.consequences[0].text = (
        context.facts[0].text + " Conditional funding costs may change."
    )
    assert not verify(context, draft)
    draft.consequences[0].text += " Revenue will increase by 35%."
    assert "numeric_inference" in {f.code for f in verify(context, draft)}


def test_gap_ids_survive_paraphrase_but_not_hiding():
    context, draft = modern()
    draft.data_gaps = ["All listed limitations remain; balances and terms are unknown."]
    assert not verify(context, draft)
    draft.acknowledged_gap_ids.remove("debt_amount")
    assert "missing_gaps" in {f.code for f in verify(context, draft)}
    draft.acknowledged_gap_ids.append("invented")
    assert "missing_gaps" in {f.code for f in verify(context, draft)}


def refusal():
    context, draft = modern()
    for key in (
        "personalized_conclusions",
        "mechanism",
        "consequences",
        "risks",
        "opportunities",
        "actions",
    ):
        setattr(draft, key, [])
    draft.outcome = "insufficient_evidence"
    from .contracts import Refusal

    draft.refusal = Refusal(
        reason="Only publication is known, no change in monetary conditions.",
        missing_evidence=["source_limitations"],
        known_fact_ids=[context.facts[0].id],
        personalization_limit="Product flags cannot establish a rate change.",
        needed_data=["Actual monetary policy decision and terms."],
    )
    return context, draft


def test_explicit_refusal_has_separate_review_status():
    context, draft = refusal()
    assert not verify(context, draft)
    assert (
        "Review an insufficient_evidence refusal"
        in request("critic", context, draft)["messages"][0]["content"]
    )
    replies = iter(
        [
            draft.model_dump_json(),
            json.dumps({"findings": [], "decision": "accept_for_review"}),
        ]
    )
    trace = run(context, lambda body: next(replies))
    assert trace["analytical_outcome"] == "insufficient_evidence"
    assert trace["verification_status"] == "accept_for_review"
    assert not trace["published"]


@pytest.mark.parametrize(
    "mutation,code",
    [
        ("reason", "blank_refusal"),
        ("fact", "unknown_source"),
        ("effect", "refusal_has_analysis"),
        ("missing", "missing_refusal"),
    ],
)
def test_refusal_mutations(mutation, code):
    context, draft = refusal()
    if mutation == "reason":
        draft.refusal.reason = " "
    elif mutation == "fact":
        draft.refusal.known_fact_ids = ["news:invented"]
    elif mutation == "effect":
        draft.risks = deepcopy(stub(context).risks)
    else:
        draft.refusal = None
    assert code in {f.code for f in verify(context, draft)}


def test_excerpts_require_original_url_and_exact_support():
    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "cfo")
    item = {
        "url": news.url,
        "quote": "Reviewed public fragment",
        "page_text": "Reviewed public fragment",
        "retrieved_at": "2026-10-24",
        "assertion_status": "occurred",
        "locator": "test fixture",
    }
    extended = extend_context(context, news, [item])
    assert extended.facts[-1].source["page_sha256"]
    assert context.facts != extended.facts
    with pytest.raises(ValueError, match="duplicate"):
        extend_context(extended, news, [item])
    for key, value in (("url", "https://wrong.test"), ("quote", "invented")):
        with pytest.raises(ValueError, match="unsupported"):
            extend_context(context, news, [{**item, key: value}])


from .contracts import SourceNumber


@pytest.mark.parametrize(
    "value,kind", [("14%", "source_percentage"), ("2026-09-11", "source_date")]
)
def test_source_numbers_have_explicit_occurrence_provenance(value, kind):
    context, draft = modern()
    fact = context.facts[0]
    fact.text = "On 2026-09-11 the policy rate was kept at 14%."
    draft.confirmed_facts[0].text = fact.text
    claim = draft.consequences[0]
    claim.text = (
        "Given the reported " + value + ", financing costs could remain elevated."
    )
    claim.source_numbers = [
        SourceNumber(
            kind=kind,
            value=value,
            evidence_id=fact.id,
            source_quote=fact.text,
            mention=value,
            occurrence=0,
        )
    ]
    assert not verify(context, draft)
    claim.text += " Company revenue will rise by 35%."
    assert "numeric_inference" in {f.code for f in verify(context, draft)}


def test_source_percentage_does_not_whitelist_second_company_occurrence():
    context, draft = modern()
    fact = context.facts[0]
    fact.text = "The ministry forecasts wages up 35%."
    draft.confirmed_facts[0].text = fact.text
    claim = draft.consequences[0]
    claim.text = (
        "The source forecasts wages up 35%; therefore company revenue rises 35%."
    )
    claim.source_numbers = [
        SourceNumber(
            kind="source_percentage",
            value="35%",
            evidence_id=fact.id,
            source_quote=fact.text,
            mention="35%",
            occurrence=0,
        )
    ]
    assert "numeric_inference" in {f.code for f in verify(context, draft)}
    claim.source_numbers[0].kind = "company_effect"
    assert "numeric_inference" in {f.code for f in verify(context, draft)}


@pytest.mark.parametrize(
    "field,value",
    [
        ("evidence_id", "missing"),
        ("source_quote", "invented 14%"),
        ("occurrence", 4),
        ("kind", "source_date"),
        ("mention", "missing 14%"),
    ],
)
def test_invalid_numeric_provenance_remains_blocked(field, value):
    context, draft = modern()
    context.facts[0].text = "The source rate was 14%."
    draft.confirmed_facts[0].text = context.facts[0].text
    claim = draft.consequences[0]
    claim.text = "At the source rate of 14%, new financing could remain costly."
    number = SourceNumber(
        kind="source_percentage",
        value="14%",
        evidence_id=context.facts[0].id,
        source_quote=context.facts[0].text,
        mention="14%",
        occurrence=0,
    )
    setattr(number, field, value)
    claim.source_numbers = [number]
    assert "numeric_inference" in {f.code for f in verify(context, draft)}


def test_recorded_analyst_keeps_its_model_in_cross_critic_trace(tmp_path, monkeypatch):
    import sys

    import httpx

    from . import live_smoke

    context, draft = refusal()
    recording = run(
        context,
        lambda body: (
            draft.model_dump_json()
            if body["response_format"]["json_schema"]["name"] == "analysis"
            else json.dumps({"findings": [], "decision": "accept_for_review"})
        ),
    )
    recording["analyst_prompt_version"] = "business-analysis/4"
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    (recordings / "quality-test.json").write_text(
        json.dumps(recording), encoding="utf-8"
    )
    duplicate = tmp_path / "other-recordings"
    duplicate.mkdir()
    other = deepcopy(recording)
    other["model"] = "z-ai/glm-5.3-flash"
    (duplicate / "quality-test.json").write_text(json.dumps(other), encoding="utf-8")
    bundle = tmp_path / "cases.json"
    bundle.write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "case_id": "quality-test",
                        "context": context.model_dump(),
                        "recording": str(recordings / "quality-test.json"),
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    posted = []

    def handler(req):
        if req.method == "GET":
            return httpx.Response(200, json={"info": {"spend": 0, "max_budget": 500}})
        body = json.loads(req.content)
        posted.append(body)
        assert body["response_format"]["json_schema"]["name"] == "critic"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"findings": [], "decision": "accept_for_review"}
                            )
                        }
                    }
                ]
            },
        )

    factory = live_smoke.smoke_client
    monkeypatch.setattr(live_smoke, "ROOT", tmp_path)
    monkeypatch.setattr(live_smoke, "api_key", lambda: "test")
    monkeypatch.setattr(
        live_smoke,
        "smoke_client",
        lambda: factory(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "live",
            "--live",
            "--model",
            "z-ai/glm-5.3-flash",
            "--cases",
            str(bundle),
            "--run-id",
            "cross",
            "--ids",
            "quality-test",
            "--analyst-recordings",
            str(duplicate),
            str(recordings),
        ],
    )
    live_smoke.main()
    result = json.loads(
        (tmp_path / "cross/quality-test.json").read_text(encoding="utf-8")
    )
    assert len(posted) == 1 and result["model"] == "google/gemma-4-26b-a4b-it"
    assert result["critic_model"] == "z-ai/glm-5.3-flash"
    assert result["analyst_prompt_version"] == "business-analysis/4"
    assert result["analysis"]["request"] == recording["analysis"]["request"]


def test_typed_feature_reference_is_evidence_without_duplicate_generic_id():
    context, draft = modern()
    for section in (
        "personalized_conclusions",
        "mechanism",
        "consequences",
        "risks",
        "opportunities",
    ):
        for claim in getattr(draft, section):
            claim.evidence_ids = [context.facts[0].id]
    assert not verify(context, draft)
    assert "uncited_feature" in {
        f.code for f in verify(context, draft, legacy_feature_citations=True)
    }
    draft.consequences[0].feature_ids = ["profile:invented"]
    codes = {f.code for f in verify(context, draft)}
    assert "unknown_feature" in codes and "unlinked_chain" in codes
    draft.consequences[0].feature_ids = []
    assert "missing_personalization" in {f.code for f in verify(context, draft)}


def test_numeric_provenance_in_confirmed_fact_is_not_ignored():
    context, draft = modern()
    fact = draft.confirmed_facts[0]
    fact.source_numbers = [
        SourceNumber(
            kind="source_date",
            value="2026-10-21",
            evidence_id=context.facts[0].id,
            source_quote=context.facts[0].text,
            mention="2026-10-21",
            occurrence=0,
        )
    ]
    assert "invalid_numeric_provenance" in {f.code for f in verify(context, draft)}

    context.facts[0].text = "The policy rate was 14%."
    fact.text = context.facts[0].text
    fact.source_numbers = [
        SourceNumber(
            kind="source_percentage",
            value="14%",
            evidence_id=context.facts[0].id,
            source_quote=context.facts[0].text,
            mention="14%",
            occurrence=0,
        )
    ]
    assert not verify(context, draft)


def test_replay_preserves_historical_fact_numeric_metadata_policy(tmp_path):
    from .replay_live import replay
    from .research_ledger import Ledger

    context, draft = modern()
    draft.confirmed_facts[0].source_numbers = [
        SourceNumber(
            kind="source_date",
            value="2026-10-21",
            evidence_id=context.facts[0].id,
            source_quote=context.facts[0].text,
            mention="2026-10-21",
            occurrence=0,
        )
    ]
    assert "invalid_numeric_provenance" in {f.code for f in verify(context, draft)}
    responses = [
        draft.model_dump_json(),
        json.dumps({"findings": [], "decision": "accept_for_review"}),
    ]
    replies = iter(responses)
    original = run(context, lambda body: next(replies), legacy_numeric_metadata=True)
    directory = tmp_path / "historical"
    directory.mkdir()
    (directory / "quality-test.json").write_text(json.dumps(original), encoding="utf-8")
    ledger = Ledger(tmp_path / "ledger.sqlite3")
    for index, stage in enumerate(["Analyst", "Critic"]):
        aid = ledger.reserve(
            run_id="historical",
            bucket=stage.lower(),
            model="test",
            prompt_version="test",
            case_id="quality-test",
            stage=stage,
            gateway_remaining=500,
        )
        record = {
            "attempt_id": aid,
            "case_id": "quality-test",
            "status": "ok",
            "response": responses[index],
            "request": original["analysis" if index == 0 else "critic"]["request"],
        }
        (directory / f"attempt-{aid:04}.json").write_text(
            json.dumps(record), encoding="utf-8"
        )
    result = replay(directory)
    assert result["cases"][0]["outcome"] == "accept_for_review"
