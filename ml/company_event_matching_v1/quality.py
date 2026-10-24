"""Conservative, quote-backed applicability over the frozen baseline matcher."""

import re

from .matching import checked, make_candidate, rank

VERSION = "economic/2"
LEVELS = ("direct", "conditional", "thematic", "no_match")
REASONS = {
    "identity_conflict_or_abstention": "Конфликт идентичности компании или недостаточные данные события.",
    "financing_or_deposit_product_not_observed": "Подходящий кредитный, лизинговый или депозитный продукт не подтверждён.",
    "foreign_rate_exposure_unconfirmed": "Не подтверждено финансирование или размещение средств в юрисдикции иностранного центрального банка.",
    "opinion_is_not_a_rate_decision": "Мнение или общий интерес к ставке не является решением о ставке или конкретным прогнозом.",
    "document_without_rate_content": "Сообщено о документе или интервью, но его значимое содержание не приведено.",
    "rate_jurisdiction_unconfirmed": "В цитате не установлена применимая юрисдикция центрального банка.",
    "domestic_rate_product_channel": "Допустим условный анализ нового или переоцениваемого финансирования / размещения средств; долг и эффект не установлены.",
    "labour_news_not_an_employer_measure": "Общая статистика или социальная новость не устанавливает применимость конкретной меры к работодателю.",
    "labour_jurisdiction_unconfirmed": "В цитате не подтверждена внутренняя юрисдикция трудовой меры.",
    "employer_scope_not_established": "Недостаточно подтверждения штата и регистрационной юрисдикции; диапазон «Менее 15» включает ноль.",
    "wage_floor_measure_unconfirmed": "Мнение или неопределённое утверждение не подтверждает меру по минимальной оплате труда.",
    "domestic_employer_wage_floor": "Допустим условный review меры по МРОТ для наблюдаемого работодателя; место работы, зарплаты и принятие нормы надо проверить.",
    "trade_country_is_not_goods_route_or_currency_exposure": "Страна ФТС не доказывает нужный товар, маршрут, контрагента или валютную экспозицию.",
    "commodity_exposure_unconfirmed": "Товарная и договорная экспозиция компании не подтверждена.",
    "regulatory_subject_status_unconfirmed": "Не подтверждены статус адресата регулирования и точная применимость правила; общего ОКВЭД недостаточно.",
    "corporate_entity_identity_unresolved": "Анонимный ID компании не связан подтверждённым идентификатором с организацией из новости.",
    "economic_exposure_not_in_profile": "В профиле нет необходимой структуры затрат, выручки или спроса для обоснования канала.",
    "no_supported_economic_bridge": "Подтверждённый экономический канал по имеющимся данным не установлен.",
}
EMPLOYEES = {"16-100", "101-250", "Более 251"}
# Registration supports only conditional domestic scope; employee location remains unknown.
DOMESTIC_REGIONS = {
    "Москва",
    "Санкт-Петербург",
    "Воронежская область",
    "Калужская область",
    "Оренбургская область",
    "Свердловская область",
    "Хабаровский край",
    "Новосибирская область",
    "Челябинская область",
    "Ульяновская область",
    "Республика Татарстан",
    "Башкортостан (Республика)",
    "Омская область",
    "Ростовская область",
    "Тюменская область",
    "Алтай (Республика)",
    "Вологодская область",
    "Иркутская область",
    "Московская область",
}


def feature(profile, field, rule, weight=0):
    return {
        "path": "raw." + field,
        "value": profile["raw"][field],
        "weight": weight,
        "rule": rule,
        "evidence": profile["provenance"]["raw"][field],
        "source_ref": f"profile:{profile['company_id']}:raw.{field}",
    }


def decide(profile, event, news):
    checked(event, news)
    if profile["raw"]["SYNTHETIC_U"] != profile["company_id"]:
        raise ValueError("company identity mismatch")
    baseline = rank(profile, [event], {news.id: news})
    original = baseline[0] if baseline else None
    raw = profile["raw"]
    text = " ".join(f.quote for f in event.facts)
    supported = {(t.kind, t.value) for t in event.tag_evidence}
    result = {
        "version": VERSION,
        "level": "no_match",
        "accepted": False,
        "reason_codes": [],
        "economic_bridge": None,
        "missing_conditions": [],
        "event_assertion_status": event.assertion_status,
        "event_evidence": [
            {
                "source_ref": f"{event.source_ref}:fact:{i}",
                "field": f.field,
                "quote": f.quote,
            }
            for i, f in enumerate(event.facts)
        ],
        "company_evidence": [],
        "candidate": None,
    }

    def finish(level, reason, bridge=None, missing=(), features=()):
        result.update(
            level=level,
            accepted=level in ("direct", "conditional"),
            reason_codes=[reason],
            reason_text=REASONS[reason],
            economic_bridge=bridge,
            missing_conditions=list(missing),
            company_evidence=list(features),
        )
        if result["accepted"]:
            card = make_candidate(
                profile, event, news, {f["path"]: f for f in features}
            )
            card.update(
                matching_version=VERSION,
                applicability=level,
                economic_bridge=bridge,
                missing_conditions=list(missing),
            )
            result["candidate"] = card
        return result

    if profile["quality"]["raw_id_conflict"] or event.status == "insufficient_data":
        return finish("no_match", "identity_conflict_or_abstention")
    if event.event_type == "key_rate":
        features = [
            f
            for f in (original or {}).get("matched_features", [])
            if f["rule"] == "key_rate_product"
            and str(f["value"]).strip() in ("1", "1.0")
        ]
        if not features:
            return finish(
                "no_match",
                "financing_or_deposit_product_not_observed",
                missing=["Confirmed relevant product flag"],
            )
        if any(k == "countries" and v != "РОССИЯ" for k, v in supported):
            return finish(
                "thematic",
                "foreign_rate_exposure_unconfirmed",
                missing=["Financing/deposits in the event jurisdiction and currency"],
                features=features,
            )
        if event.assertion_status in ("opinion", "uncertain"):
            return finish(
                "thematic",
                "opinion_is_not_a_rate_decision",
                missing=[
                    "A rate measure or explicit forecast, rather than general sentiment"
                ],
                features=features,
            )
        if re.search(r"резюме|интервью", text, re.IGNORECASE):
            return finish(
                "thematic",
                "document_without_rate_content",
                missing=["The actual policy/forecast content of the document"],
                features=features,
            )
        if not re.search(
            r"\b(?:Банк[а-я]*\s+Росси[а-я]*|Центральн[а-я]*\s+банк[а-я]*\s+Росси[а-я]*|ЦБ\s+РФ)\b",
            text,
            re.IGNORECASE,
        ):
            return finish(
                "thematic",
                "rate_jurisdiction_unconfirmed",
                missing=["Quoted identification of the relevant central bank"],
                features=features,
            )
        return finish(
            "conditional",
            "domestic_rate_product_channel",
            "Potential repricing of new/repriced financing or new/renewed deposits; no debt or effect is established.",
            [
                "Actual balance or planned transaction",
                "Currency, maturity and fixed/floating terms",
                "Forecast/proposal is not an occurred policy change",
            ],
            features,
        )
    if event.event_type == "labour_market":
        staff = feature(
            profile, "AMOUNT_WORKERS_FNS_GRADATION", "domestic_wage_floor", 10
        )
        region = feature(profile, "REGION", "registration_scope")
        if not re.search(
            r"\bМРОТ\b|минимальн[а-я]*\s+(?:размер[а-я]*\s+)?оплат[а-я]*\s+труд[а-я]*",
            text,
            re.IGNORECASE,
        ):
            return finish(
                "thematic" if original else "no_match",
                "labour_news_not_an_employer_measure",
                missing=[
                    "A specific employer measure and applicable workforce/jurisdiction"
                ],
                features=[staff],
            )
        if ("countries", "РОССИЯ") not in supported or any(
            k == "countries" and v != "РОССИЯ" for k, v in supported
        ):
            return finish(
                "thematic",
                "labour_jurisdiction_unconfirmed",
                missing=["Explicit domestic event jurisdiction"],
                features=[staff],
            )
        if (
            raw["REGION"] not in DOMESTIC_REGIONS
            or raw["AMOUNT_WORKERS_FNS_GRADATION"] not in EMPLOYEES
        ):
            return finish(
                "thematic",
                "employer_scope_not_established",
                missing=[
                    "Positive observed headcount and supported domestic registration; <15 can include zero"
                ],
                features=[staff, region],
            )
        if event.assertion_status in ("opinion", "uncertain"):
            return finish(
                "thematic",
                "wage_floor_measure_unconfirmed",
                missing=["A quoted measure or explicit forecast/proposal"],
                features=[staff, region],
            )
        return finish(
            "conditional",
            "domestic_employer_wage_floor",
            "A quoted domestic wage-floor measure may be relevant to a registered employer; no wage-cost increase is established.",
            [
                "Location and jurisdiction of employee contracts",
                "Employees paid near the applicable floor",
                "Effective date and legal adoption; forecast is not enacted law",
            ],
            [staff, region],
        )
    if event.event_type in ("logistics", "sanctions", "currency"):
        features = (original or {}).get("matched_features", [])
        return finish(
            "thematic" if features else "no_match",
            "trade_country_is_not_goods_route_or_currency_exposure",
            missing=[
                "Relevant goods, route, counterparties and currency/date of exposure"
            ],
            features=features,
        )
    if event.event_type == "commodity_prices":
        relevant = bool(
            re.search(
                r"\b(?:нефт|топлив|газ|золот)", raw["MAINOKVED_NAME"], re.IGNORECASE
            )
        )
        return finish(
            "thematic" if relevant else "no_match",
            "commodity_exposure_unconfirmed",
            missing=["Confirmed commodity/product and pricing/contract exposure"],
            features=[
                feature(profile, "MAINOKVED_CODE", "industry_context"),
                feature(profile, "MAINOKVED_NAME", "industry_context"),
            ],
        )
    if event.event_type == "regulation":
        return finish(
            "thematic",
            "regulatory_subject_status_unconfirmed",
            missing=[
                "Quoted regulated activity/subject and matching confirmed company eligibility; broad OKVED is insufficient"
            ],
            features=[
                feature(profile, "MAINOKVED_CODE", "industry_context"),
                feature(profile, "MAINOKVED_NAME", "industry_context"),
            ],
        )
    if event.event_type == "corporate":
        return finish(
            "no_match",
            "corporate_entity_identity_unresolved",
            missing=[
                "Verified identity linking the named issuer/entity to this anonymous company"
            ],
        )
    if event.event_type in ("inflation", "consumer_demand"):
        return finish(
            "thematic",
            "economic_exposure_not_in_profile",
            missing=["Relevant cost/revenue basket and pricing/demand exposure"],
        )
    return finish("no_match", "no_supported_economic_bridge")


def rank_economic(profile, events, news_by_id, clusters=None):
    cards = []
    for event in events:
        decision = decide(profile, event, news_by_id[event.news_id])
        if decision["accepted"]:
            card = decision["candidate"]
            card["event_id"] = str((clusters or {}).get(event.news_id) or event.news_id)
            cards.append(card)
    ordered = sorted(cards, key=lambda c: (-c["score"], c["event_id"], c["news_id"]))
    selected = {}
    for card in ordered:
        selected.setdefault(card["event_id"], card)
    return list(selected.values())
