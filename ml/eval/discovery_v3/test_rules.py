from types import SimpleNamespace

import pytest

from ml.eval.discovery_v3.rules import DEFAULT_CONFIG, REGIONAL_CONFIG, score_event


def score(
    quote,
    *,
    raw=None,
    event_type="other",
    assertion="occurred",
    config=DEFAULT_CONFIG,
    **values,
):
    news = SimpleNamespace(title="Статья", body=quote + " В тексте также есть лизинг.")
    event = {
        "event_id": "sample:abc",
        "status": "ok",
        "event_type": event_type,
        "subject": values.pop("subject", "Мера"),
        "assertion_status": assertion,
        "facts": [
            {
                "field": "body",
                "quote": quote,
                "start": 0,
                "end": len(quote),
                "assertion_status": assertion,
            }
        ],
    }
    profile = {
        "company_id": "U_1",
        "raw": {"SYNTHETIC_U": "U_1", **(raw or {})},
        **values,
    }
    return score_event(news, event, profile, config)


def test_outside_event_financing_does_not_create_pair():
    result = score(
        "Компания произвела 500 тонн стали.", raw={"CL_PRODUCT_LEA_MARK": "1"}
    )
    assert result["baseline_reasons"] == []
    assert result["route"] == "reserve"


def test_macro_rate_decision_is_high_but_forecast_is_review():
    raw = {"CL_PRODUCT_LOA_MARK": "1", "CL_PRODUCT_DEP_MARK": "1"}
    decision = score(
        "Банк России сохранил ключевую ставку на 14%.", raw=raw, event_type="key_rate"
    )
    forecast = score(
        "Прогноз ключевой ставки: 14%.",
        raw=raw,
        event_type="key_rate",
        assertion="forecast",
    )
    assert (decision["score"], decision["route"]) == (20, "high")
    assert (forecast["score"], forecast["route"]) == (20, "review")


@pytest.mark.parametrize(
    ("registered", "expected"), [("49.41", 35), ("49", 0), ("49.2", 0)]
)
def test_targeted_hierarchical_activity(registered, expected):
    result = score("ОКВЭД 49.4 включён в реестр.", raw={"MAINOKVED_CODE": registered})
    assert result["score"] == expected


def test_payment_share_uses_all_directional_flows_and_does_not_infer_specific_sector():
    side = {
        "all_observed": {"amount": 100},
        "candidate_external_sector_exposures": [
            {"division": "46", "amount": 25, "counterparties": 2},
            {"division": "UNKNOWN", "amount": 20, "counterparties": 10},
        ],
    }
    derived = {"payments": {"outgoing": side}}
    broad = score("Новые требования для всего ОКВЭД 46.", derived=derived)
    narrow = score("Новые требования для ОКВЭД 46.71.", derived=derived)
    evidence = next(
        item for item in broad["evidence"] if item["rule"] == "payment_exposure"
    )
    assert broad["score"] == 25
    assert evidence["direction"] == "outgoing"
    assert evidence["share_of_all"] == 0.25
    assert evidence["classified_coverage_of_all"] == 0.25
    assert narrow["score"] == 0


def test_country_requires_trade_context():
    profile = {
        "raw": {"FTS_FLAG": "1"},
        "derived": {"fts": {"reported_countries": ["Китай"]}},
    }
    result = score("Делегация посетила Китай.", **profile)
    assert result["baseline_reasons"] == ["trade_country_research"]
    assert result["score"] == 0
    assert (
        score(
            "Китай ввёл пошлины на импорт зерна.", event_type="regulation", **profile
        )["score"]
        == 15
    )


def test_direct_match_requires_an_identifier_in_subject_and_verified_evidence():
    assert score("U_1 выпустила облигации.", subject="U_1")["route"] == "high"
    assert score("Компания появилась в новостях.", subject="U_1")["score"] == 0
    assert (
        score(
            "U_1 выпустила облигации.", subject="U_1", quality={"raw_id_conflict": True}
        )["score"]
        == 0
    )


def test_minimum_wage_is_high_with_employees_but_canceled_measure_is_not():
    raw = {"AMOUNT_WORKERS_FNS_GRADATION": "16–50"}
    assert (
        score("Госдума утвердила новый МРОТ.", raw=raw, event_type="labour_market")[
            "route"
        ]
        == "high"
    )
    result = score(
        "Власти отменили повышение МРОТ.", raw=raw, event_type="labour_market"
    )
    assert result["route"] == "reserve"
    assert "explicit_contradiction" in result["reasons"]


def test_tax_requires_profile_regime_or_covered_activity():
    assert (
        score(
            "Вступили в силу новые условия налога на прибыль.", event_type="regulation"
        )["route"]
        == "reserve"
    )
    result = score(
        "Вступил в силу налоговый режим для ОКВЭД 49.4.",
        event_type="regulation",
        raw={"MAINOKVED_CODE": "49.41"},
    )
    assert (result["score"], result["route"]) == (35, "high")


@pytest.mark.parametrize(
    ("quote", "event_type", "raw"),
    [
        (
            "ФРС США сохранила ключевую ставку.",
            "key_rate",
            {"CL_PRODUCT_LOA_MARK": "1"},
        ),
        (
            "В Германии утвердили новый МРОТ.",
            "labour_market",
            {"AMOUNT_WORKERS_FNS_GRADATION": "16–50"},
        ),
        ("ЦБ сохранил ключевую ставку.", "key_rate", {"CL_PRODUCT_LOA_MARK": "1"}),
    ],
)
def test_macro_queue_requires_affirmative_domestic_scope(quote, event_type, raw):
    result = score(quote, raw=raw, event_type=event_type)
    assert result["route"] == "review"
    assert "verified_domestic_macro_scope" in result["missing_evidence"]


def test_regional_scope_routes_matching_activity_for_review_only():
    quote = "Ограничено движение грузового транспорта по трём дорогам Башкортостана."
    result = score(quote, config=REGIONAL_CONFIG, raw={"MAINOKVED_CODE": "49.41.2"})
    assert result["route"] == "review"
    assert result["reasons"] == ["sector_scope"]
    assert result["evidence"][0]["event_fact_refs"]
    assert "actual_road_route_and_restriction_window" in result["missing_evidence"]
    assert score(quote, raw={"MAINOKVED_CODE": "49.41.2"})["route"] == "reserve"
    assert (
        score(quote, config=REGIONAL_CONFIG, raw={"MAINOKVED_CODE": "49.31"})["route"]
        == "reserve"
    )
    assert (
        score(
            "Обновлены обычные дороги для грузового транспорта.",
            config=REGIONAL_CONFIG,
            raw={"MAINOKVED_CODE": "49.41.2"},
        )["route"]
        == "reserve"
    )


def test_regional_edo_does_not_infer_operator_from_unrelated_foreign_trade():
    quote = "Диадок запустил трансграничный ЭДО через операторов Казахстана и Беларуси."
    raw = {"MAINOKVED_CODE": "46.90"}
    china = {"fts": {"reported_countries": ["Китай"]}}
    kazakhstan = {"fts": {"reported_countries": ["Казахстан"]}}
    assert (
        score(quote, config=REGIONAL_CONFIG, raw=raw, derived=china)["route"]
        == "reserve"
    )
    assert (
        score(quote, config=REGIONAL_CONFIG, raw=raw, derived=kazakhstan)["route"]
        == "review"
    )


def test_marketplace_scope_requires_relevant_operation_and_activity():
    quote = "Ozon изменил порядок отгрузки продавцов на FBS."
    assert (
        score(quote, config=REGIONAL_CONFIG, raw={"MAINOKVED_CODE": "47.71"})["route"]
        == "review"
    )
    assert (
        score(quote, config=REGIONAL_CONFIG, raw={"MAINOKVED_CODE": "49.41.2"})["route"]
        == "reserve"
    )
    assert (
        score(
            "Ozon опубликовал исследование о продавцах FBS.",
            config=REGIONAL_CONFIG,
            raw={"MAINOKVED_CODE": "47.71"},
        )["route"]
        == "reserve"
    )


def test_public_procurement_rule_flags_missing_exposure_without_sending_every_supplier():
    result = score(
        "По 223-ФЗ вводится электронная приёмка по закупкам у МСП.",
        config=REGIONAL_CONFIG,
        raw={"MAINOKVED_CODE": "41.20"},
    )
    assert result["route"] == "reserve"
    assert "participation_in_covered_procurement" in result["missing_evidence"]
