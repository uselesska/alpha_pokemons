import json

import pytest

from ml.eval.gold_benchmark_v02.real_news.applicability import prepare_check
from ml.fulltext_recommendations.contracts import News
from ml.semantic_feed_v1.semantic import fingerprint

QUOTE = "Опубликован перечень кодов для вывоза отдельных химикатов."
ANCHOR = "вывоза отдельных химикатов"
AS_OF = "2026-11-26"


@pytest.fixture
def case():
    source = News(
        schema_version="news-fulltext/1",
        id="test_000000000001",
        source_id="test",
        url="https://example.org/source",
        title="Уведомление",
        body=QUOTE,
        published_at="2026-10-01T10:00:00+03:00",
        date_guessed=False,
        text_origin="feed_summary",
        categories=[],
    )
    event = {
        "event_id": source.id + ":0123456789abcdef",
        "news_id": source.id,
        "url": source.url,
        "source_version": fingerprint(source.model_dump()),
        "assertion_status": "announced",
        "facts": [{"field": "body", "start": 0, "end": len(QUOTE), "quote": QUOTE}],
    }
    observed = [
        {
            "id": "profile:c:raw.MAINOKVED_NAME",
            "path": "raw.MAINOKVED_NAME",
            "value": "Торговля оптовая промышленными химикатами",
        },
        {
            "id": "profile:c:raw.FTS_COUNTRY_NAME",
            "path": "raw.FTS_COUNTRY_NAME",
            "value": "Китай, Индия",
            "observed_active": True,
        },
    ]
    return event, source, observed


def run_trial(case, *, draft=None, review=None):
    calls = []
    default_draft = {
        "status": "candidate",
        "task": "trade_codes",
        "fact": "e0",
        "anchor": ANCHOR,
        "activity": "a0",
        "regional": False,
    }
    default_review = {
        "status": "approve",
        "role": "exact",
        "subject": "concrete_subscope",
        "geography": "not_required",
        "check": "specific",
    }

    def complete(stage, scope, request):
        evidence = json.loads(request["messages"][1]["content"])
        assert evidence["observed_activity"] == {
            "a0": "Торговля оптовая промышленными химикатами"
        }
        assert "Китай, Индия" not in request["messages"][1]["content"]
        calls.append(stage)
        if stage == "typed_check_plan":
            return json.dumps({**default_draft, **(draft or {})})
        return json.dumps({**default_review, **(review or {})})

    result = prepare_check(*case, complete, ["event", "company"], as_of=AS_OF)
    return result, calls


def test_conditional_document_check_keeps_literal_verified_evidence(case):
    result, calls = run_trial(case)
    assert calls == ["typed_check_plan", "typed_check_critic"]
    card = result["card"]
    assert card["kind"] == "applicability_check"
    assert card["modality"] == "announced"
    assert card["source_title"] == case[1].title
    assert card["source_published_at"] == case[1].published_at
    assert card["observed_activity"]["id"] == "profile:c:raw.MAINOKVED_NAME"
    assert card["evidence"]["quote"] == ANCHOR
    start, end = card["evidence"]["start"], card["evidence"]["end"]
    assert QUOTE[start:end] == ANCHOR
    assert "из деклараций" in card["action"]
    assert "Китай" not in card["action"] and "Индия" not in card["condition"]


@pytest.mark.parametrize(
    "draft",
    [
        {"action": "У компании есть импорт из Индии."},
        {"anchor": "поставки из Китая и Индии"},
        {"activity": "profile:c:raw.FTS_COUNTRY_NAME"},
    ],
)
def test_untrusted_prose_invalid_anchor_and_fts_ref_are_rejected(case, draft):
    result, calls = run_trial(case, draft=draft)
    assert result["status"] == "gate_reject"
    assert calls == ["typed_check_plan"]


def test_named_operating_geography_remains_required(case):
    result, calls = run_trial(case, draft={"regional": True})
    assert result == {"status": "reserve", "reason": "operating_geography_unobserved"}
    assert calls == ["typed_check_plan"]
    result, _ = run_trial(case, draft={"task": "route_scope"})
    assert result["reason"] == "operating_geography_unobserved"
    result, _ = run_trial(case, review={"geography": "observed"})
    assert result["status"] == "critic_reject"


def test_adjacent_role_never_reaches_a_card(case):
    result, _ = run_trial(case, review={"role": "adjacent"})
    assert result["status"] == "critic_reject"


def test_mismatched_frozen_quote_is_rejected_before_llm(case):
    event, source, profile = case
    event["facts"][0]["end"] += 1
    result, calls = run_trial((event, source, profile))
    assert result == {"status": "gate_reject", "reason": "source_evidence_mismatch"}
    assert not calls


@pytest.mark.parametrize(
    ("text", "host", "activity", "modality", "expect"),
    [
        (
            "Росздравнадзор выпустил письмо о прекращении обращения серий 340925 и 401225 инъекционного Пиридоксина.",
            "79reg.roszdravnadzor.gov.ru",
            "Торговля оптовая фармацевтической продукцией",
            "occurred",
            True,
        ),
        (
            "Росздравнадзор сообщил об отзыве препарата Вертран 24 мг серии 20450056.",
            "ns1.roszdravnadzor.gov.ru",
            "Торговля оптовая фармацевтической продукцией",
            "occurred",
            True,
        ),
        (
            "В письме Росздравнадзора указан отзыв препарата Вертран 24 мг серии 20450056.",
            "ns1.roszdravnadzor.gov.ru",
            "Торговля оптовая фармацевтической продукцией",
            "announced",
            True,
        ),
        (
            "В проекте письма Росздравнадзора указан отзыв препарата Вертран 24 мг серии 20450056.",
            "ns1.roszdravnadzor.gov.ru",
            "Торговля оптовая фармацевтической продукцией",
            "announced",
            False,
        ),
        (
            "Росздравнадзор сообщил об отзыве препарата Вертран 24 мг серии 20450056.",
            "roszdravnadzor.gov.ru",
            "Торговля оптовая электронным и телекоммуникационным оборудованием",
            "occurred",
            False,
        ),
        (
            "Росздравнадзор сообщил об отзыве препарата Вертран 24 мг серии 20450056.",
            "roszdravnadzor.gov.ru.example.org",
            "Торговля оптовая фармацевтической продукцией",
            "occurred",
            False,
        ),
        (
            "Росздравнадзор сообщил о возможном отзыве препарата Вертран 24 мг серии 20450056.",
            "roszdravnadzor.gov.ru",
            "Торговля оптовая фармацевтической продукцией",
            "proposed",
            False,
        ),
        (
            "Росздравнадзор сообщил об отзыве препарата Вертран.",
            "roszdravnadzor.gov.ru",
            "Торговля оптовая фармацевтической продукцией",
            "occurred",
            False,
        ),
        (
            "С 1 сентября действуют обновлённые санитарные правила. Роспотребнадзор разъяснил новые санитарные правила для общепита.",
            "zpp.rospotrebnadzor.ru",
            "Деятельность ресторанов и кафе",
            "occurred",
            True,
        ),
        (
            "С 1 сентября действуют обновлённые санитарные правила. Роспотребнадзор разъяснил новые санитарные правила для общепита.",
            "zpp.rospotrebnadzor.ru",
            "Торговля оптовая мясом и мясными продуктами",
            "occurred",
            False,
        ),
    ],
)
def test_exact_scope_routes_only_entitled_activity(
    case, text, host, activity, modality, expect
):
    from ml.eval.gold_benchmark_v02.real_news.applicability import prepare_exact_check

    old, source, _ = case
    source = source.model_copy(
        update={"body": text, "url": "https://" + host + "/notice"}
    )
    event = {
        **old,
        "url": source.url,
        "source_version": fingerprint(source.model_dump()),
        "assertion_status": modality,
        "facts": [{"field": "body", "start": 0, "end": len(text), "quote": text}],
    }
    features = [
        {
            "id": "profile:c:raw.MAINOKVED_NAME",
            "path": "raw.MAINOKVED_NAME",
            "value": activity,
        }
    ]
    result = prepare_exact_check(event, source, features, ["fixture", "c"])
    assert (result["status"] == "candidate") == expect
    if expect:
        evidence = result["card"]["evidence"]
        assert evidence["quote"] == text[evidence["start"] : evidence["end"]]

        def never_call(*args):
            pytest.fail("Exact scope must not dispatch paid requests")

        via_standard = prepare_check(
            event, source, features, never_call, ["fixture", "c"], as_of=AS_OF
        )
        assert via_standard == result
