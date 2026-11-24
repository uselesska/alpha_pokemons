"""Sector binding, format/4 checks and the exposure-driven A/B, without paid calls."""

import copy
import json
from functools import cache
from pathlib import Path

import pytest

from ml.eval.scripts.semantic_light_ab import paired_requests, select_pairs
from ml.event_impact_v1.candidates import expand, summary
from ml.event_impact_v1.contracts import CorpusEvent, fingerprint
from ml.event_impact_v1.exposure import bind, payment_exposures
from ml.event_impact_v1.light.engine import (
    evidence_catalog,
    request_for,
    validate_response,
)
from ml.event_impact_v1.light.sectors import VERSION
from ml.event_impact_v1.semantic_handoff import attach
from ml.event_impact_v1.test_light_guided import compact
from ml.fulltext_recommendations import assessment_request, features

PROFILES = Path("ml/company_profiles_v1/results/company_profiles.jsonl")


@cache
def profiles():
    return {
        p["company_id"]: p
        for p in map(json.loads, PROFILES.read_text(encoding="utf-8").splitlines())
    }


def profile(uid):
    return copy.deepcopy(profiles()[uid])


def two_fact_event():
    """Wording of the 24 Nov pilot case: current 14%, forecast 12.5-13.5%."""
    held = "Сегодня мы приняли решение сохранить ключевую ставку на уровне 14% годовых."
    forecast = (
        "С учетом этого мы повысили прогноз средней ключевой ставки на следующий год "
        "до 12,5–13,5%."
    )
    body = held + " " + forecast
    facts = [
        {"field": "body", "start": 0, "end": len(held), "quote": held},
        {
            "field": "body",
            "start": len(held) + 1,
            "end": len(body),
            "quote": forecast,
        },
    ]
    source = {
        "source_id": "synthetic_acceptance",
        "url": "https://example.org/rate",
        "title": "Решение по ставке",
        "body": body,
        "published_at": "2026-11-24T00:00:00+03:00",
        "date_guessed": False,
    }
    return CorpusEvent.model_validate(
        {
            "event_id": "rate",
            "event_version": 1,
            "payload": {
                "category": "monetary_policy",
                "subject": "ключевую ставку",
                "modality": "occurred",
                "event_date_text": None,
                "facts": facts,
                "uncertainty": [],
            },
            "source_refs": [
                {
                    "news_version_id": 1,
                    "input_hash": fingerprint(source),
                    "evidence": facts,
                    "source": source,
                }
            ],
        }
    )


def v4(event, proposals):
    request = request_for(event, prompt_version=VERSION)
    assert request["response_format"]["json_schema"]["name"] == "impact_light_v4"
    return validate_response(
        event,
        request,
        {"hypotheses": proposals, "information_gaps": [], "data_to_find": []},
        receipt_ref="fixture_replay:" + request["request_key"],
    )


def sector_proposal(event=None, **changes):
    base_event, p = compact()
    event = event or base_event
    ref = next(iter(evidence_catalog(event)))
    p["trigger"]["evidence_ref"] = ref
    p["evidence_refs"] = [ref]
    p["affected_sectors"] = [
        {
            "okved": "01",
            "effect_on": "revenue",
            "direction": "increase",
            "basis": "Гарантированный покупатель зерна у сельхозпроизводителей",
        }
    ]
    p["checks"] = []
    p.update(changes)
    return event, p


def test_payment_share_is_measured_against_all_flows_not_the_confirmed_subset():
    grain_trader = profile("U_12750")
    side = grain_trader["derived"]["payments"]["outgoing"]
    # The profile's subset share says 100%, from one counterparty.
    assert side["sector_exposures"][0]["amount_share"] == 1.0
    assert "ОКВЭД 46 — 100%" in next(
        f["value"] for f in features(grain_trader) if f["path"] == "derived.payments"
    )
    # Against all observed outgoing flows it is under 3%: not an exposure.
    assert not [e for e in payment_exposures(grain_trader) if e.side == "suppliers"]


def test_own_activity_binds_by_hierarchical_code_and_cites_existing_feature():
    grain_trader = profile("U_12750")
    observed = features(grain_trader)
    sector = {"effect_on": "prices", "direction": "change"}
    for code, expected in (
        ("46.21", True),
        ("46.2", True),
        ("46", True),
        ("46.3", False),
    ):
        links = bind(
            [{**sector, "okved": code}], grain_trader, observed_features=observed
        )
        own = [link for link in links if link["link"] == "own_activity"]
        assert bool(own) is expected, code
        if own:
            assert own[0]["feature"]["id"] == "profile:U_12750:raw.MAINOKVED_CODE"


def test_material_payment_share_becomes_an_explicit_citable_feature():
    exposures = [e for p in profiles().values() for e in payment_exposures(p)]
    assert exposures, "sample should contain material counterparty sectors"
    e = exposures[0]
    assert e.share_of_all >= 0.2 and e.counterparties >= 2
    assert (
        ".division." in e.feature["id"]
        and "не доказывает договор" in e.feature["value"]
    )


def test_v4_rejects_mechanism_whose_condition_the_source_contradicts():
    event = two_fact_event()
    refs = {r.quote[:7]: r.ref_id for r in evidence_catalog(event).values()}
    held, forecast = refs["Сегодня"], refs["С учето"]
    _, p = sector_proposal(event)
    p["trigger"]["direction"] = "unchanged"
    p["steps"][0]["direction"] = "unknown"
    p["steps"][0]["relationship"] = "unknown"
    p["applicability_conditions"] = [
        {"code": "forecast_above_current", "description": "Прогноз выше текущей ставки"}
    ]
    p["checks"] = [
        {
            "condition_code": "forecast_above_current",
            "left": {"evidence_ref": forecast, "value": 13.5},
            "op": "gt",
            "right": {"evidence_ref": held, "value": 14},
        }
    ]
    result = v4(event, [p])
    assert result.status == "failed"
    assert result.rejected[0]["reason"] == (
        "source_contradicts_condition:forecast_above_current"
    )
    p["checks"][0]["op"] = "lt"
    assert v4(event, [p]).status == "complete"
    p["checks"][0]["left"]["value"] = 12.0
    assert v4(event, [p]).rejected[0]["reason"] == "check_value_not_in_source"


def test_v4_keeps_validated_sectors_and_rejects_unknown_codes():
    event, p = sector_proposal()
    hypothesis = v4(event, [p]).hypotheses[0]
    assert [s.okved for s in hypothesis.affected_sectors] == ["01"]
    assert hypothesis.model_dump()["affected_sectors"][0]["effect_on"] == "revenue"
    bad = copy.deepcopy(p)
    bad["affected_sectors"][0]["okved"] = "04"
    assert v4(event, [bad]).status == "failed"


def test_older_hypotheses_serialize_exactly_as_before():
    event, p = compact()
    from ml.event_impact_v1.test_light_guided import check

    h = check(event, [p]).hypotheses[0]
    assert "affected_sectors" not in h.model_dump()


def context_for(uid, event):
    ref = next(iter(evidence_catalog(event).values()))
    return {
        "event_id": event.event_id,
        "company_id": uid,
        "source": {
            "url": ref.url,
            "published_at": ref.published_at,
            "date_guessed": ref.date_guessed,
        },
        "event_facts": [
            {
                "id": "fact:1",
                "field": ref.field,
                "start": ref.start,
                "end": ref.end,
                "quote": ref.quote,
            }
        ],
        "company_features": features(profile(uid)),
    }, ref


def test_semantic_receives_only_bound_candidates_with_citable_features():
    event, p = sector_proposal()
    p["affected_sectors"][0]["okved"] = "46.21"
    h = v4(event, [p]).hypotheses[0]
    bound_ctx, ref = context_for("U_12750", event)
    augmented = attach(
        bound_ctx,
        [h],
        news_version_id=ref.news_version_id,
        source_hash=ref.source_input_hash,
        profile=profile("U_12750"),
    )
    links = augmented["impact_research"][0]["bound_exposures"]
    assert links[0]["link"] == "own_activity"
    ids = {f["id"] for f in augmented["company_features"]}
    assert {link["feature_id"] for link in links} <= ids
    assert "extension/2" in assessment_request(augmented)["messages"][0]["content"]

    software_ctx, _ = context_for("U_44792", event)
    unbound = attach(
        software_ctx,
        [h],
        news_version_id=ref.news_version_id,
        source_hash=ref.source_input_hash,
        profile=profile("U_44792"),
    )
    assert "impact_research" not in unbound
    assert unbound["impact_research_unbound"] == 1
    assert unbound["company_features"] == software_ctx["company_features"]


def test_ab_arms_may_differ_only_by_research_and_its_bound_features():
    exposed = next(uid for uid, prof in profiles().items() if payment_exposures(prof))
    division = payment_exposures(profile(exposed))[0].division
    event, p = sector_proposal()
    p["affected_sectors"][0]["okved"] = division
    h = v4(event, [p]).hypotheses[0]
    baseline, ref = context_for(exposed, event)
    with_light = attach(
        baseline,
        [h],
        news_version_id=ref.news_version_id,
        source_hash=ref.source_input_hash,
        profile=profile(exposed),
    )
    assert len(with_light["company_features"]) > len(baseline["company_features"])
    paired_requests_inputs = (
        {**baseline, "pair_id": "x", "event_modality": "occurred"},
        {**with_light, "pair_id": "x", "event_modality": "occurred"},
    )
    a, b = paired_requests(*paired_requests_inputs)
    assert a["messages"][0]["content"] == b["messages"][0]["content"]
    forged = copy.deepcopy(paired_requests_inputs[1])
    forged["company_features"].append(
        {"id": "profile:x:raw.SECRET", "path": "raw.SECRET"}
    )
    with pytest.raises(ValueError, match="unexplained"):
        paired_requests(paired_requests_inputs[0], forged)


def test_expansion_separates_additions_from_main_shortlist_and_sampling_is_seeded():
    from ml.fulltext_recommendations.contracts import News

    event, p = sector_proposal()
    p["affected_sectors"][0]["okved"] = "46"
    h = v4(event, [p]).hypotheses[0]
    source = event.source_refs[0].source
    news = News.model_validate(
        {
            **source.model_dump(),
            "schema_version": "news-fulltext/1",
            "id": "synthetic_acceptance_000000000001",
            "categories": [],
            "text_origin": "article",
        }
    )
    rows = expand(event.event_id, news, [h], profiles().values())
    s = summary(rows)
    assert s["bound_pairs"] == len(rows) > 0
    assert s["additions_not_in_main_shortlist"] + s[
        "enrichments_of_main_shortlist"
    ] == len(rows)
    assert all(link["okved"] == "46" for r in rows for link in r["links"])
    unbound = [
        (event.event_id, u)
        for u in profiles()
        if u not in {r["company_id"] for r in rows}
    ]
    first = select_pairs(rows, unbound, additions=3, enrichments=1, controls=2, seed=7)
    assert first == select_pairs(
        rows, unbound, additions=3, enrichments=1, controls=2, seed=7
    )
    assert {kind for *_, kind in first} <= {"addition", "enrichment", "unbound_control"}


def test_fresh_event_subject_projection_is_verbatim_and_informative():
    from ml.eval.scripts.select_fresh_events import verbatim_subject

    quotes = [
        "За январь – сентябрь поставки нефти и газового конденсата через пролив упали."
    ]
    projected = verbatim_subject("Поставки нефти и газового конденсата", quotes)
    assert projected == "поставки нефти и газового конденсата"
    assert projected in quotes[0]
    assert verbatim_subject("Итоги за январь", quotes) is None


def test_check_label_is_not_required_but_numbers_are_still_verified():
    event = two_fact_event()
    refs = {r.quote[:7]: r.ref_id for r in evidence_catalog(event).values()}
    _, p = sector_proposal(event)
    p["trigger"]["direction"] = "unchanged"
    p["steps"][0]["direction"] = "unknown"
    p["steps"][0]["relationship"] = "unknown"
    check = {
        "condition_code": "CHK1",
        "left": {"evidence_ref": refs["С учето"], "value": 13.5},
        "op": "gt",
        "right": {"evidence_ref": refs["Сегодня"], "value": 14},
    }
    p["checks"] = [check]
    assert v4(event, [p]).rejected[0]["reason"] == "source_contradicts_condition:CHK1"
    check["op"] = "lt"
    assert v4(event, [p]).status == "complete"


@pytest.mark.parametrize(
    "text,direction",
    [
        ("Сокращение числа магазинов продолжилось.", "decrease"),
        ("Рост цен на услуги ускорился.", "increase"),
    ],
)
def test_direction_nouns_count_as_explicit(text, direction):
    from ml.event_impact_v1.test_discovery import example

    event = CorpusEvent.model_validate(example(text, subject=text.split()[0]))
    _, p = sector_proposal(event)
    p["trigger"]["direction"] = direction
    p["steps"][0]["direction"] = direction
    p["steps"][0]["relationship"] = "positive"
    assert v4(event, [p]).status == "complete"


def test_format5_sends_anonymous_portfolio_and_validates_against_it():
    from ml.event_impact_v1.exposure import portfolio_activities
    from ml.event_impact_v1.light.sectors import VERSION5

    portfolio = portfolio_activities(profiles().values())
    text = json.dumps(portfolio, ensure_ascii=False)
    assert "U_" not in text and "group_" not in text
    classes = {a["okved"]: a["companies"] for a in portfolio["registered_activities"]}
    assert classes["46.90"] == 11 and sum(classes.values()) == len(profiles())
    event, p = sector_proposal()
    request = request_for(event, prompt_version=VERSION5, portfolio=portfolio)
    assert request["input"]["portfolio"] == portfolio
    assert request["response_format"]["json_schema"]["name"] == "impact_light_v5"
    result = validate_response(
        event,
        request,
        {"hypotheses": [p], "information_gaps": [], "data_to_find": []},
        receipt_ref="fixture_replay:" + request["request_key"],
    )
    assert result.status == "complete" and result.hypotheses[0].affected_sectors
    with pytest.raises(ValueError, match="portfolio"):
        request_for(event, prompt_version=VERSION5)


def test_class_level_sector_is_not_bound_through_division_payments():
    exposed = next(uid for uid, prof in profiles().items() if payment_exposures(prof))
    prof = profile(exposed)
    division = payment_exposures(prof)[0].division
    observed = features(prof)
    sector = {"effect_on": "prices", "direction": "change"}
    whole = bind([{**sector, "okved": division}], prof, observed_features=observed)
    assert any(link["link"] in {"customers", "suppliers"} for link in whole)
    narrow = bind(
        [{**sector, "okved": division + ".1"}], prof, observed_features=observed
    )
    assert not [link for link in narrow if link["link"] in {"customers", "suppliers"}]
