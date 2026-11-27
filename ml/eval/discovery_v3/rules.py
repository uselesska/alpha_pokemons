"""Event-scoped, offline discovery and observable exposure routing."""

import re
from dataclasses import asdict, dataclass
from functools import cache

from ml.semantic_feed_v1.discovery import SUBJECTS
from ml.semantic_feed_v1.semantic import fingerprint

from .sector_scope import event_scopes, matching_market

DISCOVERY_VERSION = "event-discovery/3"
REGIONAL_VERSION = "event-discovery/3-sector-scope/1"
ACTIVE = {"1", "1.0"}
PRODUCTS = ("CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK", "CL_PRODUCT_DEP_MARK")
PRODUCT_CUES = {
    "CL_PRODUCT_LOA_MARK": r"кредит|[зЗ]а[её]м",
    "CL_PRODUCT_LEA_MARK": r"лизинг",
    "CL_PRODUCT_DEP_MARK": r"депозит|вклад",
}
WORKFORCE = ("AMOUNT_WORKERS_FNS_GRADATION", "AMOUNT_WORKERS_SPARK_GRADATION")
FINANCING = r"\b(?:ключев\w*\s+ставк|процентн\w*\s+ставк|кредит|лизинг|депозит|вклад)"
LABOUR = r"мрот|зарплат|оплат\w* труда|работодател"
TRADE = r"\b(?:импорт|экспорт|пошлин|тариф|санкц|ввоз|вывоз|тамож)"
ACTION = r"\b(?:сохран|остав|сниз|сниж|повыс|повыш|увелич|установ|утверд|принял|подпис|вступил|ввод|в[её]л)"
CANCELLED = r"(?:отмен\w*|отклон\w*|не\s+(?:вступил\w*|утверд\w*))\s+(?:\w+\s+){0,3}(?:повышен|снижен|изменен|проект|мер[ау])"
POLICY_RATE = r"\bключев\w*\s+ставк"
OKVED = r"\d{2}(?:\.\d{1,2}){0,2}"
EXPLICIT_OKVED = re.compile(rf"\bОКВЭД(?:-2)?\s+({OKVED})(?!\d|\.\d)", re.IGNORECASE)
DOMESTIC = r"(?:банк\w*\s+россии|центробанк\w*\s+россии|\bросси[ия]\b|российск\w*|\bРФ\b|госдум\w*)"
FOREIGN_AUTHORITY = r"\b(?:ФРС|ЕЦБ|США|ЕС|еврозон\w*|британск\w*|великобритан\w*|германи\w*|франци\w*|кита[йяе]|американск\w*)\b"
INDUSTRIES = {**SUBJECTS, "fish": r"\b(?:рыб\w*|fish\w*)"}
# Exact, narrow sector phrases supplement explicit codes in verified facts.
SECTORS = (
    (r"\bгрузов\w*\s+(?:автомобильн\w*\s+)?автоперевоз", "49.4"),
    (r"\bгрузов\w*\s+автомобильн\w*\s+перевоз", "49.4"),
    (r"\bоптов\w*\s+торговл\w*\s+(?:топлив|нефтепродукт)", "46.71"),
    (r"\bоптов\w*\s+торговл\w*\s+промышленн\w*\s+химикат", "46.75"),
)


@dataclass(frozen=True)
class Config:
    high: int = 40
    review: int = 15
    payment_share: float = 0.20
    payment_counterparties: int = 2
    protect_macro: bool = True
    sector_review: bool = False
    direct_weight: int = 50
    okved_weight: int = 35
    payment_weight: int = 25
    financing_weight: int = 20
    workforce_weight: int = 20
    trade_weight: int = 15
    lexical_weight: int = 5
    contradiction_weight: int = -30


DEFAULT_CONFIG = Config()
REGIONAL_CONFIG = Config(sector_review=True)


@cache
def rule_version(config):
    values = asdict(config)
    if not values.pop("sector_review"):
        return fingerprint({"version": DISCOVERY_VERSION, "config": values})
    return fingerprint({"version": REGIONAL_VERSION, "config": values})


def has(pattern, text):
    return re.search(pattern, text, re.IGNORECASE) is not None


def domestic_measure(quote, source_id, event_type):
    if has(FOREIGN_AUTHORITY, quote):
        return False
    domestic_issuer = (
        source_id in {"cbr_press", "cbr_events"} and event_type == "key_rate"
    )
    return domestic_issuer or has(DOMESTIC, quote)


def fact_text(news, event):
    texts = (
        (news["title"], news["body"])
        if isinstance(news, dict)
        else (news.title, news.body)
    )
    sources = dict(zip(("title", "body"), texts, strict=True))
    suffix = event["event_id"].rsplit(":", 1)[-1]
    return [
        (f"news:{event['event_id'].rsplit(':', 1)[0]}:{suffix}:fact:{idx}", fact)
        for idx, fact in enumerate(event["facts"])
        if (text := sources.get(fact["field"])) is not None
        and type(fact.get("start")) is int
        and type(fact.get("end")) is int
        and 0 <= fact["start"] < fact["end"] <= len(text)
        and text[fact["start"] : fact["end"]] == fact["quote"]
    ]


def activity_matches(affected, registered):
    if not re.fullmatch(OKVED, registered):
        return False
    if affected == registered or registered.startswith(affected + "."):
        return True
    return (
        "." in affected
        and registered.startswith(affected)
        and registered[len(affected) : len(affected) + 1].isdigit()
    )


def payment_matches(profile, sectors, config):
    """Measure classified peers against all observed flows of that direction."""
    for direction, data in profile.get("derived", {}).get("payments", {}).items():
        if direction not in {"incoming", "outgoing"} or not data:
            continue
        total = data.get("all_observed", {}).get("amount", 0)
        if total <= 0:
            continue
        rows = [
            r
            for r in data.get("candidate_external_sector_exposures", [])
            if re.fullmatch(r"\d{2}", r["division"]) and 0 < r["amount"] <= total
        ]
        coverage = sum(r["amount"] for r in rows) / total
        if coverage > 1:
            continue
        for row in rows:
            code = row["division"]
            share = row["amount"] / total
            if (
                code in sectors
                and share >= config.payment_share
                and row["counterparties"] >= config.payment_counterparties
            ):
                yield (
                    sectors[code],
                    f"derived.payments.{direction}.candidate_external_sector_exposures.{code}",
                    {
                        "direction": direction,
                        "share_of_all": share,
                        "classified_coverage_of_all": coverage,
                        "counterparties": row["counterparties"],
                    },
                )


def score_event(news, event, profile, config=DEFAULT_CONFIG):
    evidence = []
    baseline = set()
    missing = set()
    uid = profile["company_id"]
    raw = profile.get("raw", {})
    source_id = (
        news.get("source_id")
        if isinstance(news, dict)
        else getattr(news, "source_id", None)
    )
    event_type = event.get("event_type")
    facts = fact_text(news, event)
    if raw.get("SYNTHETIC_U") != uid or profile.get("quality", {}).get(
        "raw_id_conflict"
    ):
        missing.add("verified_company_identity")
        facts = []
    elif not facts or len(facts) != len(event["facts"]):
        missing.add("verified_event_evidence")
        facts = []
    elif event.get("status") == "insufficient_data":
        missing.add("sufficient_event_evidence")
        facts = []

    def add(rule, weight, fact, path=None, **details):
        evidence.append(
            {
                "rule": rule,
                "weight": weight,
                "event_fact_ref": fact,
                "profile_feature_ref": f"profile:{uid}:{path}" if path else None,
                **details,
            }
        )

    sectors = {}
    lexical = {}
    corporate = []
    financing, observed_products, workforce, trades = {}, {}, {}, {}
    macro, cancelled, warnings = {}, {}, {}
    countries = profile.get("derived", {}).get("fts", {}).get("reported_countries", [])
    for ref, fact in facts:
        quote, assertion = fact["quote"], fact["assertion_status"]
        if uid == event.get("subject", "").strip() and has(
            rf"(?<!\w){re.escape(uid)}(?!\w)", quote
        ):
            corporate.append(ref)
        for name, pattern in INDUSTRIES.items():
            if has(pattern, quote) and has(pattern, raw.get("MAINOKVED_NAME", "")):
                lexical.setdefault(name, ref)
        for code in EXPLICIT_OKVED.findall(quote):
            sectors.setdefault(code, ref)
        for pattern, code in SECTORS:
            if has(pattern, quote):
                sectors.setdefault(code, ref)
        policy_rate = has(POLICY_RATE, quote)
        for product in PRODUCTS:
            if raw.get(product) in ACTIVE and has(FINANCING, quote):
                financing.setdefault(product, ref)
                if policy_rate or has(PRODUCT_CUES[product], quote):
                    observed_products.setdefault(product, ref)
                if (
                    policy_rate
                    and has(ACTION, quote)
                    and assertion in {"announced", "occurred"}
                ):
                    if domestic_measure(quote, source_id, event_type):
                        macro.setdefault("key_rate", ref)
                    else:
                        missing.add("verified_domestic_macro_scope")
        if has(LABOUR, quote):
            for field in WORKFORCE:
                if raw.get(field, "").strip():
                    workforce.setdefault(field, ref)
                    if (
                        has(r"\bМРОТ\b", quote)
                        and has(ACTION, quote)
                        and assertion in {"announced", "occurred"}
                    ):
                        if domestic_measure(quote, source_id, event_type):
                            macro.setdefault("minimum_wage", ref)
                        else:
                            missing.add("verified_domestic_macro_scope")
        if raw.get("FTS_FLAG") in ACTIVE:
            for country in countries:
                if country and country.casefold() in quote.casefold():
                    baseline.add("trade_country_research")
                if (
                    country
                    and has(TRADE, quote)
                    and has(rf"(?<!\w){re.escape(country)}(?!\w)", quote)
                ):
                    trades.setdefault(country, ref)
        if has(CANCELLED, quote) and assertion in {"announced", "occurred"}:
            cancelled.setdefault("cancelled_measure", ref)
        if has(r"\b(?:снизи\w*|снижен\w*)", quote):
            warnings.setdefault("down", ref)
        if has(r"\b(?:повыс\w*|повышен\w*)", quote):
            warnings.setdefault("up", ref)
        if has(r"\b(?:налог|НДС|акциз)", quote):
            missing.add("applicable_tax_regime_and_scope")
            if has(ACTION, quote) and assertion in {"announced", "occurred"}:
                macro.setdefault("tax", ref)

    baseline.update(f"subject_activity:{name}" for name in lexical)
    if financing:
        baseline.add("financing_research")
    if workforce:
        baseline.add("employer_research")
    if corporate:
        add(
            "resolved_company_subject",
            config.direct_weight,
            corporate[0],
            "raw.SYNTHETIC_U",
        )
    code = raw.get("MAINOKVED_CODE", "").strip()
    matches = [(k, v) for k, v in sectors.items() if activity_matches(k, code)]
    if matches:
        sector, ref = max(matches, key=lambda match: len(match[0]))
        add(
            "okved_match", config.okved_weight, ref, "raw.MAINOKVED_CODE", sector=sector
        )
        missing.add("affected_activity_and_actual_business_scope")
    elif lexical:
        add(
            "lexical_match",
            config.lexical_weight,
            next(iter(lexical.values())),
            "raw.MAINOKVED_NAME",
        )
        missing.add("precise_affected_activity")
    elif sectors and not code:
        missing.add("registered_activity_code")

    payments = list(payment_matches(profile, sectors, config)) if sectors else []
    for index, (ref, path, details) in enumerate(payments):
        add(
            "payment_exposure",
            config.payment_weight if index == 0 else 0,
            ref,
            path,
            **details,
        )
    if payments:
        missing.add("payment_purpose_contract_and_active_relationship")
    elif sectors:
        missing.add("sufficient_directional_payment_evidence")

    if observed_products and event_type in {
        "key_rate",
        "currency",
        "inflation",
        "regulation",
    }:
        product, ref = next(iter(observed_products.items()))
        add(
            "observed_financing_product", config.financing_weight, ref, f"raw.{product}"
        )
        missing.add("applicable_financing_jurisdiction_and_contract")
    if workforce and event_type in {"labour_market", "regulation"}:
        field, ref = next(iter(workforce.items()))
        add("observed_workforce", config.workforce_weight, ref, f"raw.{field}")
        missing.add("applicable_workforce_jurisdiction_and_contract")
    if trades and event_type in {
        "regulation",
        "sanctions",
        "currency",
        "logistics",
        "commodity_prices",
    }:
        country, ref = next(iter(trades.items()))
        add(
            "trade_exposure",
            config.trade_weight,
            ref,
            "derived.fts.reported_countries",
            country=country,
        )
        missing.add("actual_trade_flow_goods_currency_and_contract")
    if cancelled:
        add(
            "explicit_contradiction",
            config.contradiction_weight,
            next(iter(cancelled.values())),
        )
    if len(warnings) == 2:
        missing.add("reconcile_direction_between_facts")
    if facts and event.get("assertion_status") not in {"announced", "occurred"}:
        missing.add("unconfirmed_event_modality")

    score = sum(item["weight"] for item in evidence)
    route = (
        "high"
        if score >= config.high
        else "review"
        if score >= config.review
        else "reserve"
    )
    override = None
    if corporate:
        route, override = "high", "protected_company_subject"
    elif cancelled or len(warnings) == 2 or "unconfirmed_event_modality" in missing:
        if route == "high":
            route, override = "review", "requires_grounding_review"
    elif config.protect_macro and (
        ("key_rate" in macro and event_type == "key_rate")
        or ("minimum_wage" in macro and event_type == "labour_market")
        or (
            event_type == "regulation"
            and macro.get("tax") is not None
            and any(ref == macro["tax"] for _, ref in matches)
        )
    ):
        route, override = "high", "protected_macro_exposure"
    if (
        config.sector_review
        and route == "reserve"
        and facts
        and not cancelled
        and len(warnings) < 2
    ):
        for scope, refs in event_scopes(
            tuple((ref, fact["quote"]) for ref, fact in facts)
        ):
            if not scope.activity_codes:
                missing.update(scope.missing_evidence)
                continue
            if not any(
                activity_matches(affected, code) for affected in scope.activity_codes
            ):
                continue
            integrator_candidate = (
                scope.name == "cross_border_document_exchange"
                and any(activity_matches(family, code) for family in ("62.01", "62.02"))
            )
            if not integrator_candidate and not matching_market(
                scope.name,
                " ".join(fact["quote"] for _, fact in facts),
                " ".join(countries),
            ):
                continue
            weight = config.review - score
            add(
                "sector_scope",
                weight,
                refs[0],
                "raw.MAINOKVED_CODE",
                scope=scope.name,
                event_fact_refs=list(refs),
                activity_code=code,
            )
            score += weight
            route, override = "review", "requires_sector_scope_verification"
            missing.update(scope.missing_evidence)
            break
    if not evidence and not missing:
        missing.add("observable_exposure")
    return {
        "baseline_reasons": sorted(baseline),
        "score": score,
        "route": route,
        "reasons": sorted({item["rule"] for item in evidence}),
        "evidence": evidence,
        "missing_evidence": sorted(missing),
        "route_override": override,
        "rule_version": rule_version(config),
        "discovery_version": REGIONAL_VERSION
        if config.sector_review
        else DISCOVERY_VERSION,
    }
