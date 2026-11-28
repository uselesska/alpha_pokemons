"""Ordinal estimate of potential operational impact from cited consequences."""

import re

CORE = {"MAINOKVED_CODE", "MAINOKVED_NAME"}
OPERATIONS = {
    "AMOUNT_WORKERS_FNS_GRADATION",
    "AMOUNT_WORKERS_SPARK_GRADATION",
    "FTS_FLAG",
    "FTS_COUNTRY_NAME",
    "derived.payments",
    "CL_PRODUCT_LOA_MARK",
    "CL_PRODUCT_LEA_MARK",
    "CL_PRODUCT_DEP_MARK",
    "CL_PRODUCT_RKO_MARK",
    "CL_PRODUCT_ZPP_MARK",
    "FACTORING_MARK",
}
STATUS = "qualitative_exposure_v1"


# A high level requires BOTH a gating event in a cited fact and a concrete
# consequence in the risk/opportunity that cites it. The headline is not input.
RESTRICTION = re.compile(
    r"\b(?:запрет\w*|запрещ\w*|ограничени\w*|обязательн\w*|реестр\w*|"
    r"требовани\w*|требуется|регистраци\w*|приостанов\w*|отзыв\w*|отозва\w*)"
)
DISRUPTION = re.compile(
    r"\b(?:срыв\w* (?:экспортных |действующих )?(?:поставок|контрактов|обязательств)|"
    r"неисполнени\w* (?:договорных )?обязательств|"
    r"(?:блокировк\w*|приостановк\w*|остановк\w*|прекращени\w*) (?:этих |экспортных )?"
    r"(?:продаж|отгрузок|оборота|поставок|производства)|"
    r"потер\w* канала (?:продаж|сбыта)|невозможност\w* (?:их )?"
    r"(?:(?:легально|законно|легальной|законной|законного|легального|продолжать) )+"
    r"(?:оказывать|продаж\w*|ведени\w*|ввода|постав\w*))"
)
OPENING = re.compile(
    r"\b(?:снят\w* (?:запрет|ограничени)|отмен\w* (?:запрет|ограничени)|"
    r"разреш[её]н\w* (?:экспорт|ввоз|вывоз)|возобнов\w* (?:ввоз|вывоз|допуск))"
)
ACCESS = re.compile(
    r"\b(?:возобновить (?:экспорт|поставки|продажи)|вернуться на рынок|"
    r"выйти на (?:ранее закрытый|новый) рынок)"
)
FINANCIAL = re.compile(
    r"\b(?:марж\w*|выручк\w*|ликвидност\w*|оборотного капитала|процентн\w* расход\w*)"
)
OPERATING_COST = re.compile(
    r"\b(?:штраф\w*|издерж\w*|затрат\w*|задерж\w* (?:поставок|при[её]мки|в поставках)|отказ\w* от при[её]мки)"
)
PAPERWORK = re.compile(
    r"\b(?:документооборот\w*|документаци\w*|отч[её]тност\w*|переоформлени\w*)"
)


def asserted(pattern, text):
    # Ignore a denied or explicitly avoided consequence within the same clause.
    for match in pattern.finditer(text):
        before = re.split(r"[.,;!?]", text[: match.start()])[-1]
        after = re.split(r"[.,;!?]", text[match.end() :])[0]
        if re.search(
            r"(?:избеж\w*|предотврат\w*|отмен\w*|снят\w*|исключ\w*|отсутств\w*|без|не привед\w*|"
            r"не вызовет|не грозит|не вводится|не вводит|нет риска|снизи\w* риск)(?:\s+[а-яё-]+){0,4}\s*$",
            before,
        ):
            continue
        if re.match(
            r"\s+(?:нет\b|отсутств\w*|не\s+(?:ожида\w*|предвид\w*|произойд\w*|введ\w*))",
            after,
        ):
            continue
        return True
    return False


def estimate(decision, consequences):
    if decision not in {"direct", "supported_conditional"}:
        return None
    best = None
    for side, text, columns, quotes in consequences:
        if not text or not columns & (CORE | OPERATIONS):
            continue
        original = text
        text = text.lower()
        gate, outcome = (
            (RESTRICTION, DISRUPTION) if side == "risks" else (OPENING, ACCESS)
        )
        if asserted(outcome, text) and any(
            asserted(gate, quote.lower()) for quote in quotes
        ):
            level = "high"
            reason = original
        elif asserted(FINANCIAL, text):
            level, reason = (
                "medium",
                "Последствие затрагивает финансовые показатели компании.",
            )
        elif asserted(OPERATING_COST, text):
            level, reason = (
                "medium",
                "Последствие затрагивает расходы или исполнение операций.",
            )
        elif PAPERWORK.search(text):
            level, reason = (
                "low",
                "Требуется изменить оформление документов.",
            )
        elif columns & CORE:
            level, reason = (
                "medium",
                "Последствие связано с основной деятельностью компании.",
            )
        else:
            level, reason = "low", "Выявлено влияние на отдельную операцию компании."
        score = {"low": 0.25, "medium": 0.5, "high": 0.75}[level]
        if best is None or score > best["score"]:
            link = (
                "Связь условная."
                if decision == "supported_conditional"
                else "Связь прямая."
            )
            best = {"level": level, "score": score, "basis": f"{reason} {link}"}
    return best


def candidate_estimate(payload):
    analysis = payload["business_analysis"]
    context = analysis["context"]
    features = {
        f["id"]: f.get("source", {}).get("column") for f in context["company_features"]
    }
    facts = {f["id"]: f["text"] for f in context.get("facts", []) if f.get("text")}
    consequences = (
        (
            side,
            claim.get("text"),
            {features[i] for i in claim.get("feature_ids", []) if i in features},
            [facts[i] for i in claim.get("evidence_ids", []) if i in facts],
        )
        for side in ("risks", "opportunities")
        for claim in analysis["draft"][side]
        if facts.keys() & set(claim.get("evidence_ids", []))
    )
    return estimate(payload["semantic"]["result"]["decision"], consequences)


def stored_estimate(card):
    """Recover the same inputs from a historical published card."""
    assessment = card["relevance"].get("assessment") or {}
    if (
        card["impact"]["level"] != "unknown"
        or assessment.get("impact_status") != "not_assessed"
    ):
        return None
    sources = {s["id"]: s for s in card["sources"]}
    matched = {f["ref"] for f in card["relevance"]["matched_features"]}
    consequences = []
    for side in ("risks", "opportunities"):
        for claim in card[side]:
            news = {
                s
                for s in claim["source_ids"]
                if sources.get(s, {}).get("type") == "news"
            }
            cited = {
                sources[s]["title"]
                for s in claim["source_ids"]
                if sources.get(s, {}).get("type") == "profile"
            }
            columns = cited.intersection(matched, claim.get("feature_refs", []))
            quotes = [
                c["quote"]
                for c in claim.get("citations", [])
                if c["source_id"] in news and c["quote"].strip()
            ]
            # Earlier cards link claims and confirmed facts to a common article.
            # This supports scope only: never infer a hard gate from another fact.
            if not quotes and (
                "citations" in claim
                or not any(
                    news.intersection(f["source_ids"])
                    for f in card.get("event", {}).get("facts", [])
                )
            ):
                continue
            consequences.append((side, claim.get("text"), columns, quotes))
    return estimate(assessment["decision"], consequences)
