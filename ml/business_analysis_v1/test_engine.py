import json
from copy import deepcopy
from pathlib import Path

import pytest

from ml.company_event_matching_v1.matching import load_profiles, rank
from ml.news_events_v1.pipeline import baseline, read_snapshot

from .contracts import Draft
from .engine import build_context, run, verify


def cases():
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    rate = next(n for n in news if baseline(n).event_type == "key_rate")
    labour = next(n for n in news if baseline(n).event_type == "labour_market")
    for item in (rate, labour):
        event = baseline(item)
        profile = next(p for p in profiles if rank(p, [event], {item.id: item}))
        card = rank(profile, [event], {item.id: item})[0]
        yield item, event, profile, card


def stub(context):
    refs = [context.facts[0].id]
    features = [context.company_features[0].id] if context.company_features else []

    def claim(text, status="hypothesis"):
        return {
            "text": text,
            "evidence_ids": refs + features,
            "feature_ids": features,
            "status": status,
        }

    rate = context.event_type == "key_rate"
    mechanism = (
        "Р•СЃР»Рё РёР·РјРµРЅСЏС‚СЃСЏ СѓСЃР»РѕРІРёСЏ РЅРѕРІРѕРіРѕ С„РёРЅР°РЅСЃРёСЂРѕРІР°РЅРёСЏ РёР»Рё СЂРµС„РёРЅР°РЅСЃРёСЂРѕРІР°РЅРёСЏ, СЃС‚РѕРёРјРѕСЃС‚СЊ РѕР±РѕСЂРѕС‚РЅРѕРіРѕ РєР°РїРёС‚Р°Р»Р° РјРѕР¶РµС‚ РёР·РјРµРЅРёС‚СЊСЃСЏ; РїРµСЂРµРґР°С‡Р° Р·Р°РІРёСЃРёС‚ РѕС‚ С‚РёРїР° СЃС‚Р°РІРєРё Рё РґР°С‚С‹ РїРµСЂРµСЃРјРѕС‚СЂР° РґРѕРіРѕРІРѕСЂР°."
        if rate
        else "Р•СЃР»Рё РґРµС„РёС†РёС‚ СЂР°Р±РѕС‚РЅРёРєРѕРІ Р·Р°С‚СЂРѕРЅРµС‚ РЅСѓР¶РЅС‹Рµ РїСЂРѕС„РµСЃСЃРёРё, СЂРѕСЃС‚ Р·Р°С‚СЂР°С‚ РЅР° РЅР°Р№Рј РјРѕР¶РµС‚ РїРѕРІС‹СЃРёС‚СЊ СЃРµР±РµСЃС‚РѕРёРјРѕСЃС‚СЊ Рё РѕРіСЂР°РЅРёС‡РёС‚СЊ РІС‹РїСѓСЃРє; СЌС„С„РµРєС‚ Р·Р°РІРёСЃРёС‚ РѕС‚ РІР°РєР°РЅСЃРёР№ Рё РїСЂРѕРёР·РІРѕРґРёС‚РµР»СЊРЅРѕСЃС‚Рё."
    )
    action = {
        "cfo": "РџСЂРѕРІРµСЂРёС‚СЊ Р±СЋРґР¶РµС‚ Р·Р°С‚СЂР°С‚ Рё С‡СѓРІСЃС‚РІРёС‚РµР»СЊРЅРѕСЃС‚СЊ РґРµРЅРµР¶РЅРѕРіРѕ РїРѕС‚РѕРєР° Рє СЃС†РµРЅР°СЂРёСЋ.",
        "treasurer": "РџСЂРѕРІРµСЂРёС‚СЊ РєР°Р»РµРЅРґР°СЂСЊ Р»РёРєРІРёРґРЅРѕСЃС‚Рё Рё СЃСЂРѕРєРё РїРµСЂРµСЃРјРѕС‚СЂР° РґРѕРіРѕРІРѕСЂРѕРІ.",
        "ceo": "РџСЂРѕРІРµСЂРёС‚СЊ РІР»РёСЏРЅРёРµ СЃС†РµРЅР°СЂРёСЏ РЅР° РІС‹РїСѓСЃРє Рё РёРЅРІРµСЃС‚РёС†РёРѕРЅРЅС‹Рµ РїСЂРёРѕСЂРёС‚РµС‚С‹.",
        "owner": "РџСЂРѕРІРµСЂРёС‚СЊ СѓСЃС‚РѕР№С‡РёРІРѕСЃС‚СЊ СЃС‚СЂР°С‚РµРіРёРё Рё РїРѕС‚СЂРµР±РЅРѕСЃС‚СЊ РІ РєР°РїРёС‚Р°Р»Рµ.",
        "chief_accountant": "РџСЂРѕРІРµСЂРёС‚СЊ РґРѕРіРѕРІРѕСЂРЅС‹Рµ РѕСЃРЅРѕРІР°РЅРёСЏ Рё РѕС‚СЂР°Р¶РµРЅРёРµ Р·Р°С‚СЂР°С‚ РІ СѓС‡С‘С‚Рµ.",
    }[context.role]
    fact = claim(context.facts[0].text, "supported")
    fact["assertion_status"] = context.facts[0].assertion_status
    return Draft(
        confirmed_facts=[fact],
        personalized_conclusions=[
            claim(
                "РќР°Р±Р»СЋРґР°РµРјС‹Р№ РїСЂРёР·РЅР°Рє СѓРєР°Р·С‹РІР°РµС‚ РЅР° РєР°РЅР°Р» РІРѕР·РјРѕР¶РЅРѕР№ С‡СѓРІСЃС‚РІРёС‚РµР»СЊРЅРѕСЃС‚Рё; СЂР°Р·РјРµСЂ СЌРєСЃРїРѕР·РёС†РёРё РЅРµРёР·РІРµСЃС‚РµРЅ."
            )
        ],
        mechanism=[claim(mechanism)],
        consequences=[
            claim(
                "РџСЂРё СЂРµР°Р»РёР·Р°С†РёРё СѓСЃР»РѕРІРёР№ РІРѕР·РјРѕР¶РµРЅ РїРµСЂРµСЃРјРѕС‚СЂ РѕРїРµСЂР°С†РёРѕРЅРЅРѕРіРѕ Р±СЋРґР¶РµС‚Р°."
            )
        ],
        risks=[
            claim(
                "Р’РѕР·РјРѕР¶РµРЅ СЂРѕСЃС‚ Р·Р°С‚СЂР°С‚ РїСЂРё РЅРµР±Р»Р°РіРѕРїСЂРёСЏС‚РЅРѕРј СЃС†РµРЅР°СЂРёРё."
            )
        ],
        opportunities=[
            claim(
                "РџСЂРё Р±Р»Р°РіРѕРїСЂРёСЏС‚РЅРѕРј СЃС†РµРЅР°СЂРёРё РІРѕР·РјРѕР¶РЅРѕ СЃРЅРёР¶РµРЅРёРµ Р·Р°С‚СЂР°С‚; СѓСЃР»РѕРІРёСЏ РЅСѓР¶РЅРѕ РїСЂРѕРІРµСЂРёС‚СЊ."
            )
        ],
        actions=[claim(action, "question")],
        bank_view=[],
        assumptions=[
            "Р­С‚Рѕ СЂСѓРєРѕРїРёСЃРЅС‹Р№ stub, Р° РЅРµ СЂРµР·СѓР»СЊС‚Р°С‚ СЂР°Р±РѕС‚С‹ РјРѕРґРµР»Рё."
        ],
        data_gaps=context.data_gaps,
    )


@pytest.mark.parametrize("index", [0, 1])
def test_workflow(index):
    news, event, profile, card = list(cases())[index]
    context = build_context(news, event, card, profile, "cfo")
    draft = stub(context)
    responses = iter(
        [
            draft.model_dump_json(),
            json.dumps({"findings": [], "decision": "accept_for_review"}),
        ]
    )
    trace = run(context, lambda request: next(responses))
    assert trace["verification_status"] == "accept_for_review"
    assert not trace["published"]
    assert trace["deterministic_findings"] == []
    assert "unavailable" in context.data_gaps[-1]


def test_adversarial_checks():
    news, event, profile, card = next(cases())
    context = build_context(news, event, card, profile, "treasurer")
    draft = stub(context)
    draft.confirmed_facts[0].text = "Forecast has happened"
    draft.personalized_conclusions[0].feature_ids = ["invented"]
    draft.risks[0].text = "Loss 100 RUB"
    draft.risks[0].status = "supported"
    draft.bank_view = deepcopy(draft.confirmed_facts)
    draft.actions[0].evidence_ids = ["missing"]
    draft.mechanism = []
    draft.data_gaps = []
    codes = {f.code for f in verify(context, draft)}
    assert {
        "unsupported_fact",
        "unknown_feature",
        "numeric_inference",
        "categorical_inference",
        "unknown_source",
        "missing_mechanism",
        "missing_gaps",
    } <= codes
    bad = deepcopy(card)
    bad["matched_features"][0]["value"] = "invented"
    with pytest.raises(ValueError, match="candidate"):
        build_context(news, event, bad, profile, "cfo")
    with pytest.raises(ValueError):
        build_context(news, event, card, profile, "invalid_role")


def test_bank_and_semantic_gate():
    news, event, profile, card = next(cases())
    material = {
        "event_type": event.event_type,
        "stale": False,
        "quote": "review fixture",
        "page_text": "review fixture",
        "page": 1,
        "id": "test-only",
        "date": "2026-09-11",
        "file": "test-only.txt",
    }
    context = build_context(news, event, card, profile, "ceo", [material])
    assert context.bank_position[0].source["page"] == 1
    responses = iter(
        [
            stub(context).model_dump_json(),
            json.dumps(
                {
                    "findings": [
                        {
                            "code": "weak_causality",
                            "path": "mechanism",
                            "detail": "Needs expert review",
                        }
                    ],
                    "decision": "revise",
                }
            ),
        ]
    )
    assert (
        run(context, lambda request, responses=responses: next(responses))[
            "verification_status"
        ]
        == "revise"
    )
    material["quote"] = "absent"
    with pytest.raises(ValueError, match="bank"):
        build_context(news, event, card, profile, "ceo", [material])


def test_controls():
    controls = json.loads(
        Path("ml/business_analysis_v1/fixtures/control.json").read_text(
            encoding="utf-8"
        )
    )
    rows, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    news_by_id = {n.id: n for n in rows}
    profiles = {
        p["company_id"]: p
        for p in load_profiles(
            Path("ml/company_profiles_v1/results/company_profiles.jsonl")
        )
    }
    for case in controls["cases"]:
        if "news_id" not in case:
            continue
        news = news_by_id[case["news_id"]]
        event = baseline(news)
        profile = profiles[case["company_id"]]
        cards = rank(profile, [event], news_by_id)
        context = build_context(
            news, event, cards[0] if cards else None, profile, "cfo"
        )
        if not cards:
            # An empty model answer is valid abstention, never invented company exposure.
            draft = Draft(
                **{
                    k: []
                    for k in (
                        "confirmed_facts",
                        "personalized_conclusions",
                        "mechanism",
                        "consequences",
                        "risks",
                        "opportunities",
                        "actions",
                        "bank_view",
                        "assumptions",
                    )
                },
                data_gaps=context.data_gaps,
            )
            responses = iter(
                [
                    draft.model_dump_json(),
                    json.dumps({"findings": [], "decision": "accept_for_review"}),
                ]
            )
            assert (
                run(context, lambda request, responses=responses: next(responses))[
                    "verification_status"
                ]
                == "insufficient_evidence"
            )
        elif event.assertion_status in ("forecast", "proposed"):
            draft = stub(context)
            draft.confirmed_facts[0].assertion_status = "occurred"
            assert "assertion_changed" in {f.code for f in verify(context, draft)}
