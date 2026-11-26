import json

import pytest

from ml.event_scope_v1 import discovery, okved, scope

NEWS_ID = "garant_0123456789ab"


def event(facts, event_type="regulation", assertion="occurred"):
    return {
        "event_id": NEWS_ID + ":abcdef0123456789",
        "status": "ok",
        "event_type": event_type,
        "assertion_status": assertion,
        "subject": "s",
        "jurisdiction": "Россия",
        "temporal_status": "t",
        "facts": [
            {"field": "body", "quote": q, "assertion_status": assertion} for q in facts
        ],
        "information_gaps": [],
    }


def profile(uid, code, *, loans=False, workers="", fts=None, payments=None):
    raw = {
        "SYNTHETIC_U": uid,
        "MAINOKVED_CODE": code,
        "MAINOKVED_NAME": "x",
        "REGION": "Москва",
        "FTS_FLAG": "1.0" if fts else "0.0",
        "AMOUNT_WORKERS_FNS_GRADATION": workers,
        "AMOUNT_WORKERS_SPARK_GRADATION": "",
        "CL_PRODUCT_LOA_MARK": "1.0" if loans else "0.0",
        "CL_PRODUCT_LEA_MARK": "0.0",
        "CL_PRODUCT_DEP_MARK": "0.0",
        "FACTORING_MARK": "0.0",
    }
    return {
        "company_id": uid,
        "raw": raw,
        "quality": {"raw_id_conflict": False},
        "derived": {
            "fts": {"reported_countries": fts or []},
            "payments": payments or {},
        },
    }


def scope_record(affected, breadth="sector"):
    return {
        "status": "ok",
        "scope": {
            "schema_version": "event-scope/1",
            "breadth": breadth,
            "affected": affected,
            "goods": [],
            "geography": [],
            "gaps": [],
        },
    }


def affected(code, role="importer", fact_ids=(0,)):
    return {
        "okved": code,
        "role": role,
        "channel": "cost",
        "mechanism": "Если компания закупает товар, меняется цена закупки.",
        "fact_ids": list(fact_ids),
    }


def test_okved_hierarchy():
    assert okved.depth("46") == 1 and okved.depth("46.7") == 2
    assert okved.depth("46.71") == 3 and okved.depth("46.71.2") == 4
    assert okved.relation("46.71", "46.71.2") == "within"
    assert okved.relation("46.71.2", "46.71") == "covers"
    assert okved.relation("46.1", "46.71") is None
    assert not okved.valid("04.1") and not okved.valid("46.711")


def test_parse_drops_bad_entries_but_keeps_scope():
    ev = event(["Пошлина на диоксид титана приостановлена", "Мера действует полгода"])
    raw = json.dumps(
        {
            "schema_version": "event-scope/1",
            "breadth": "niche",
            "affected": [
                affected("46.75"),
                affected("04.1"),
                affected("20.12", fact_ids=(3,)),
                affected("46.75"),
            ],
            "goods": ["диоксид титана"],
            "geography": [],
            "gaps": [],
        }
    )
    parsed, dropped = scope.parse(raw, ev)
    assert [a["okved"] for a in parsed["affected"]] == ["46.75"]
    assert {d["reason"] for d in dropped} == {
        "unknown_okved_class",
        "unknown_fact_id",
        "duplicate",
    }


def test_explicit_codes_survive_model_answer():
    ev = event(["Требования распространяются на компании с ОКВЭД 49.41"])

    class Fake:
        def complete(self, body):
            assert "MAINOKVED" not in json.dumps(body, ensure_ascii=False)
            return json.dumps(
                {
                    "schema_version": "event-scope/1",
                    "breadth": "sector",
                    "affected": [],
                    "goods": [],
                    "geography": [],
                    "gaps": [],
                }
            )

    record = scope.event_scope(
        type(
            "N",
            (),
            {
                "id": NEWS_ID,
                "title": "t",
                "source_id": "garant",
                "published_at": "2026-11-20T00:00:00+03:00",
            },
        )(),
        ev,
        Fake(),
    )
    assert record["status"] == "ok"
    assert [a["okved"] for a in record["scope"]["affected"]] == ["49.41"]


def test_scope_pause_propagates_and_bad_answer_falls_back():
    ev = event(["x"])
    news = type(
        "N",
        (),
        {
            "id": NEWS_ID,
            "title": "t",
            "source_id": "garant",
            "published_at": "2026-11-20T00:00:00+03:00",
        },
    )()

    class Paused:
        def complete(self, body):
            raise ValueError("offline_cache_miss")

    class Broken:
        def complete(self, body):
            return "{}"

    with pytest.raises(ValueError, match="offline_cache_miss"):
        scope.event_scope(news, ev, Paused())
    assert scope.event_scope(news, ev, Broken())["status"] == "fallback"


def test_activity_match_beats_macro_and_counts_audience():
    ev = event(["ЕЭК приостановила антидемпинговую пошлину на диоксид титана из Китая"])
    profiles = {
        "U_1": profile("U_1", "46.75.2", loans=True, workers="101-250"),
        "U_2": profile("U_2", "41.20", loans=True, workers="101-250"),
        "U_3": profile("U_3", "46.38", loans=True),
    }
    found = discovery.match_event(
        NEWS_ID, ev, scope_record([affected("46.75")]), profiles
    )
    assert set(found) == {"U_1"}
    match = found["U_1"]
    assert match["primary"] == "activity" and not match["macro"]
    assert match["channels"][0]["relation"] == "within"
    assert match["channels"][0]["event_fact_ids"] == [
        f"news:{NEWS_ID}:abcdef0123456789:fact:0"
    ]
    assert match["audience"] == 1


def test_key_rate_is_macro_and_ranks_below_specific_match():
    rate = event(
        ["Банк России сохранил ключевую ставку на уровне 16%"],
        event_type="key_rate",
        assertion="announced",
    )
    profiles = {
        f"U_{i}": profile(f"U_{i}", "41.20", loans=True, workers="16-100")
        for i in range(10)
    }
    rate_match = discovery.match_event(NEWS_ID, rate, None, profiles)["U_0"]
    assert rate_match["primary"] == "financing" and rate_match["macro"]
    niche = event(["Ограничен вывоз отдельных удобрений"])
    profiles["U_0"]["raw"]["MAINOKVED_CODE"] = "46.75"
    niche_match = discovery.match_event(
        NEWS_ID, niche, scope_record([affected("46.75", role="exporter")]), profiles
    )["U_0"]
    assert niche_match["priority"] > rate_match["priority"]


def test_word_in_text_alone_is_not_a_channel():
    ev = event(["В отчёте упомянута сталь и газета"], event_type="other")
    found = discovery.match_event(
        NEWS_ID,
        ev,
        scope_record([], breadth="multi_sector"),
        {"U_1": profile("U_1", "24.10")},
    )
    assert found == {}


def test_counterparty_share_uses_all_external_flows():
    payments = {
        "outgoing": {
            "candidate_external_denominators": {"amount": 1000},
            "candidate_external_known_sector_amount_share": 0.5,
            "candidate_external_sector_exposures": [
                {"division": "20", "amount": 400, "counterparties": 3},
                {"division": "UNKNOWN", "amount": 500, "counterparties": 9},
                {"division": "46", "amount": 100, "counterparties": 1},
            ],
        }
    }
    company = profile("U_1", "22.21", payments=payments)
    ev = event(
        ["Цены на пигменты для пластмасс выросли"], event_type="commodity_prices"
    )
    found = discovery.match_event(
        NEWS_ID,
        ev,
        scope_record([affected("20.12", role="producer")]),
        {"U_1": company},
    )
    channel = found["U_1"]["channels"][0]
    assert channel["kind"] == "counterparty"
    assert channel["counterparty_side"] == "suppliers"
    assert channel["share"] == 0.4
    small = profile(
        "U_2",
        "22.21",
        payments={
            "outgoing": {
                **payments["outgoing"],
                "candidate_external_denominators": {"amount": 10000},
            }
        },
    )
    assert (
        discovery.match_event(
            NEWS_ID, ev, scope_record([affected("20.12")]), {"U_2": small}
        )
        == {}
    )


def test_trade_country_needs_trade_context():
    company = profile("U_1", "47.71", fts=["КИТАЙ"])
    plain = event(["Делегация из Китая посетила выставку"], event_type="other")
    duty = event(["Введена пошлина на ввоз обуви из Китая"], event_type="regulation")
    assert discovery.match_event(NEWS_ID, plain, None, {"U_1": company}) == {}
    found = discovery.match_event(NEWS_ID, duty, None, {"U_1": company})
    assert found["U_1"]["primary"] == "trade"


def test_broad_audience_counts_as_macro():
    ev = event(["Изменены правила для всей оптовой торговли"])
    profiles = {f"U_{i}": profile(f"U_{i}", "46.90") for i in range(4)}
    profiles["U_9"] = profile("U_9", "41.20")
    found = discovery.match_event(NEWS_ID, ev, scope_record([affected("46")]), profiles)
    assert len(found) == 4 and all(m["macro"] for m in found.values())


def test_real_portfolio_macro_audience():
    rate = event(
        ["Совет директоров Банка России принял решение снизить ключевую ставку"],
        event_type="key_rate",
        assertion="occurred",
    )
    found = discovery.match_event(NEWS_ID, rate, None, discovery.portfolio())
    assert len(found) >= 80 and all(m["macro"] for m in found.values())


def test_foreign_rate_decision_opens_no_financing_channel():
    turkey = event(
        ["ЦБ Турции снизил ключевую ставку до 36%"],
        event_type="key_rate",
        assertion="occurred",
    )
    turkey["jurisdiction"] = "Турция"
    company = {"U_1": profile("U_1", "41.20", loans=True)}
    assert discovery.match_event(NEWS_ID, turkey, None, company) == {}
    russia = event(["Банк России снизил ключевую ставку"], event_type="key_rate")
    assert (
        discovery.match_event(NEWS_ID, russia, None, company)["U_1"]["primary"]
        == "financing"
    )


def test_trade_fact_needs_trade_words_for_every_event_type():
    company = {"U_1": profile("U_1", "47.71", fts=["КИТАЙ"])}
    visit = event(["Делегация из Китая посетила выставку"], event_type="regulation")
    assert discovery.match_event(NEWS_ID, visit, None, company) == {}
    duty = event(["Введена пошлина на ввоз обуви из Китая"], event_type="other")
    assert (
        discovery.match_event(NEWS_ID, duty, None, company)["U_1"]["primary"] == "trade"
    )


def test_payment_channel_marks_division_precision():
    payments = {
        "incoming": {
            "candidate_external_denominators": {"amount": 1000},
            "candidate_external_known_sector_amount_share": 0.9,
            "candidate_external_sector_exposures": [
                {"division": "46", "amount": 400, "counterparties": 4}
            ],
        }
    }
    company = {"U_1": profile("U_1", "10.11", payments=payments)}
    ev = event(["Изменены правила оптовой торговли топливом"])
    narrow = discovery.match_event(
        NEWS_ID, ev, scope_record([affected("46.71", role="seller")]), company
    )["U_1"]
    whole = discovery.match_event(
        NEWS_ID, ev, scope_record([affected("46", role="seller")]), company
    )["U_1"]
    channel = narrow["channels"][0]
    assert channel["precision"] == "division" and channel["affected_depth"] == 3
    assert narrow["unconfirmed"] == ["counterparty_activity_within_division"]
    assert whole["unconfirmed"] == [] and whole["priority"] > narrow["priority"]


def test_regional_scope_lowers_companies_registered_elsewhere():
    ev = event(
        ["В Псковской области ограничили проезд грузовиков"], event_type="logistics"
    )
    local = profile("U_1", "49.41")
    local["raw"]["REGION"] = "Псковская область"
    remote = profile("U_2", "49.41")
    remote["raw"]["REGION"] = "Камчатский край"
    record = scope_record([affected("49.41", role="carrier")])
    record["scope"]["geography"] = ["Псковская область"]
    found = discovery.match_event(NEWS_ID, ev, record, {"U_1": local, "U_2": remote})
    assert found["U_1"]["channels"][0]["geography"] == "registration_region_match"
    assert found["U_2"]["channels"][0]["geography"] == "unconfirmed"
    assert found["U_2"]["unconfirmed"] == ["operating_region"]
    assert found["U_1"]["priority"] - found["U_2"]["priority"] == 20
    record["scope"]["geography"] = ["Камчатский край"]
    moved = discovery.match_event(NEWS_ID, ev, record, {"U_1": local, "U_2": remote})
    assert moved["U_2"]["priority"] > moved["U_1"]["priority"]


def test_economy_wide_scope_stays_macro_with_a_matching_code():
    rate = event(["Банк России снизил ключевую ставку"], event_type="key_rate")
    lessor = {
        "U_1": profile("U_1", "64.91", loans=True),
        "U_2": profile("U_2", "41.20"),
        "U_3": profile("U_3", "47.71"),
    }
    record = scope_record(
        [affected("64.91", role="lender_or_lessor")], breadth="economy_wide"
    )
    match = discovery.match_event(NEWS_ID, rate, record, lessor)["U_1"]
    assert match["primary"] == "activity" and match["macro"] is True
    loan = next(c for c in match["channels"] if c["kind"] == "financing")
    assert discovery.channel_is_macro(match, loan)
    activity = match["channels"][0]
    assert not discovery.channel_is_macro(match, activity)


def test_timeout_makes_an_incomplete_scope_not_an_empty_one():
    news = type(
        "N",
        (),
        {
            "id": NEWS_ID,
            "title": "t",
            "source_id": "garant",
            "published_at": "2026-11-20T00:00:00+03:00",
        },
    )()
    ev = event(["Застройщики получат новые требования к проектам"])

    class Timeout:
        def complete(self, body):
            raise ValueError("gateway_timeout")

    class Invalid:
        def complete(self, body):
            raise ValueError("gateway_invalid_response")

    record = scope.event_scope(news, ev, Timeout())
    assert record["status"] == "incomplete" and record["error"] == "gateway_timeout"
    assert record["status"] not in scope.COMPLETE
    assert scope.event_scope(news, ev, Invalid())["status"] == "fallback"


def test_economy_wide_scope_without_macro_channel_stays_specific():
    rule = event(["Новые требования распространяются на всех застройщиков"])
    portfolio = {
        "U_1": profile("U_1", "41.20"),
        "U_2": profile("U_2", "47.71"),
        "U_3": profile("U_3", "46.38"),
    }
    record = scope_record(
        [affected("41", role="regulated_subject")], breadth="economy_wide"
    )
    match = discovery.match_event(NEWS_ID, rule, record, portfolio)["U_1"]
    assert match["primary"] == "activity" and match["macro"] is False


def test_bare_city_name_is_regional():
    ev = event(["В Москве ограничили въезд грузовиков днём"], event_type="logistics")
    moscow = profile("U_1", "49.41")
    other = profile("U_2", "49.41")
    other["raw"]["REGION"] = "Свердловская область"
    record = scope_record([affected("49.41", role="carrier")])
    record["scope"]["geography"] = ["Москва"]
    found = discovery.match_event(NEWS_ID, ev, record, {"U_1": moscow, "U_2": other})
    assert found["U_1"]["channels"][0]["geography"] == "registration_region_match"
    assert found["U_2"]["channels"][0]["geography"] == "unconfirmed"
    record["scope"]["geography"] = ["Россия"]
    national = discovery.match_event(NEWS_ID, ev, record, {"U_2": other})
    assert national["U_2"]["channels"][0]["geography"] is None


def test_individual_entrepreneurs_are_not_india():
    wage = event(
        ["Госдума приняла закон о повышении МРОТ для индивидуальных предпринимателей"],
        event_type="labour_market",
    )
    wage["subject"] = "МРОТ для индивидуальных предпринимателей"
    company = {"U_1": profile("U_1", "41.20", workers="101-250")}
    assert (
        discovery.match_event(NEWS_ID, wage, None, company)["U_1"]["primary"]
        == "workforce"
    )


def test_republic_word_does_not_match_another_republic():
    ev = event(
        ["В Башкортостане ограничили движение грузовиков"], event_type="logistics"
    )
    tatar = profile("U_1", "49.41")
    tatar["raw"]["REGION"] = "Республика Татарстан"
    record = scope_record([affected("49.41", role="carrier")])
    record["scope"]["geography"] = ["Республика Башкортостан"]
    found = discovery.match_event(
        NEWS_ID, ev, record, {"U_1": tatar, "U_2": profile("U_2", "47.71")}
    )
    assert found["U_1"]["channels"][0]["geography"] == "unconfirmed"


def test_configuration_errors_are_not_stored_as_a_scope():
    news = type(
        "N",
        (),
        {
            "id": NEWS_ID,
            "title": "t",
            "source_id": "garant",
            "published_at": "2026-11-20T00:00:00+03:00",
        },
    )()

    class Misconfigured:
        def complete(self, body):
            raise ValueError("reasoning_setting_unverified")

    with pytest.raises(ValueError, match="reasoning_setting_unverified"):
        scope.event_scope(news, event(["x"]), Misconfigured())


def test_scope_uses_verified_generation_settings():
    body = scope.request(
        type(
            "N",
            (),
            {
                "id": NEWS_ID,
                "title": "t",
                "source_id": "garant",
                "published_at": "2026-11-20T00:00:00+03:00",
            },
        )(),
        event(["x"]),
    )
    assert body["reasoning_effort"] == "high"


def test_single_fact_index_is_repaired_and_lost_entries_make_a_partial_scope():
    news = type(
        "N",
        (),
        {
            "id": NEWS_ID,
            "title": "t",
            "source_id": "garant",
            "published_at": "2026-11-20T00:00:00+03:00",
        },
    )()

    def answer(entries):
        class Fake:
            def complete(self, body):
                return json.dumps(
                    {
                        "schema_version": "event-scope/1",
                        "breadth": "sector",
                        "affected": entries,
                        "goods": [],
                        "geography": [],
                        "gaps": [],
                    }
                )

        return Fake()

    single = event(["Застройщики обязаны раскрывать сроки"])
    record = scope.event_scope(news, single, answer([affected("41", fact_ids=(1,))]))
    assert record["status"] == "ok"
    assert record["scope"]["affected"][0]["fact_ids"] == [0]
    assert record["dropped"] == [{"okved": "41", "reason": "repaired_fact_id"}]
    double = event(["Застройщики обязаны раскрывать сроки", "Норма с марта"])
    record = scope.event_scope(news, double, answer([affected("41", fact_ids=(5,))]))
    assert record["status"] == "partial" and record["status"] not in scope.COMPLETE


def test_bare_city_without_portfolio_region_is_regional():
    ev = event(["В Казани ограничили работу летних кафе"], event_type="regulation")
    moscow = profile("U_1", "56.10")
    record = scope_record([affected("56.10", role="regulated_subject")])
    record["scope"]["geography"] = ["Казань"]
    found = discovery.match_event(
        NEWS_ID, ev, record, {"U_1": moscow, "U_2": profile("U_2", "41.20")}
    )
    assert found["U_1"]["channels"][0]["geography"] == "unconfirmed"
    for national in (["Россия"], ["ЕАЭС"], ["Китай"]):
        record["scope"]["geography"] = national
        again = discovery.match_event(
            NEWS_ID, ev, record, {"U_1": moscow, "U_2": profile("U_2", "41.20")}
        )
        assert again["U_1"]["channels"][0]["geography"] is None
