"""Evidence-backed review routes for regional and sector-specific events."""

import re
from dataclasses import dataclass
from functools import lru_cache


@dataclass(frozen=True)
class ScopeRule:
    name: str
    cues: tuple[str, ...]
    activity_codes: tuple[str, ...]
    missing_evidence: tuple[str, ...]


RULES = (
    ScopeRule(
        "municipal_bus_procurement",
        (r"\bавтобус\w*|\bНЕФАЗ\b", r"\bлизинг\w*|\bмуниципальн\w*\s+закуп\w*"),
        ("45.19", "64.91"),
        ("municipal_procurement_and_eligible_vehicle",),
    ),
    ScopeRule(
        "coal_terminal_capacity",
        (r"\bуг(?:л|ол)\w*", r"\bтерминал\w*|\bперевал\w*"),
        ("46.71.1", "52.29"),
        ("cargo_port_and_terminal_access",),
    ),
    ScopeRule(
        "produce_aggregation",
        (r"\bовощ\w*|\bплодоовощ\w*", r"\bагроагрегатор\w*|\bсбор\w*\s+парти\w*"),
        ("46.31", "52.29"),
        ("produce_supply_channel_and_geography",),
    ),
    ScopeRule(
        "energy_drink_retail_rule",
        (
            r"\bэнергетик\w*|\bтонизирующ\w*\s+напит\w*",
            r"\bрозничн\w*\s+продаж\w*",
            r"\bмероприяти\w*",
        ),
        ("46.34", "47.25"),
        ("restricted_retail_outlet_place_and_time",),
    ),
    ScopeRule(
        "dairy_import_labelling",
        (r"\bмолочн\w*\s+продукц\w*", r"\bЕАЭС\b", r"\bномер\w*\s+парти\w*"),
        ("46.33",),
        ("eaeu_imported_product_and_shelf_life",),
    ),
    ScopeRule(
        "appliance_output",
        (
            r"\bстиральн\w*\s+машин\w*|\bхолодильник\w*|\bморозильник\w*",
            r"\bпроизводств\w*|\bвыпуск\w*",
        ),
        ("46.43", "47.54"),
        ("domestic_appliance_assortment",),
    ),
    ScopeRule(
        "road_freight_restriction",
        (
            r"\bгрузов\w*\s+(?:(?:и|пассажирск\w*)\s+){0,3}транспорт\w*|\bгрузовик\w*",
            r"\bограничен\w*\s+движени\w*|\bзакры\w*",
            r"\bдорог\w*|\bтрасс\w*",
        ),
        ("49.4", "52.29"),
        ("actual_road_route_and_restriction_window",),
    ),
    ScopeRule(
        "software_compatibility_certification",
        (r"(?<!\w)1[СC](?!\w)", r"\bсертификац\w*|\bсовместим\w*"),
        ("62.01", "62.02"),
        ("uses_or_integrates_platform_and_needs_certification",),
    ),
    ScopeRule(
        "water_utility_pipes",
        (r"\bтруб[а-яё]*\b", r"\bводоснабжен\w*|\bводоотведен\w*"),
        ("42.21", "46.73.3", "46.74"),
        ("pipe_type_diameter_and_delivery_market",),
    ),
    ScopeRule(
        "cross_border_document_exchange",
        (
            r"\bДиадок\w*|\bЭДО\b",
            r"\bтрансграничн\w*|\bзарубежн\w*",
            r"\bоператор\w*|\bроуминг\w*",
        ),
        ("46.90", "52.29", "62.01"),
        ("uses_edo_operator_and_has_supported_counterparty",),
    ),
    ScopeRule(
        "ceramic_sanitaryware_standard",
        (
            r"\bГОСТ\b",
            r"\bсанитарн\w*\s+(?:керамич\w*|издели\w*)|\bсантехническ\w*\s+керамик\w*",
        ),
        ("23.42", "41.20", "46.44", "46.73.3", "46.74", "71.12.2"),
        ("covered_sanitaryware_and_company_role",),
    ),
    ScopeRule(
        "parking_design_requirements",
        (
            r"\bавтостоян\w*|\bгараж\w*",
            r"\bпроектирован\w*|\bпланиров\w*",
            r"\bСП\s+113\.13330|\bтребован\w*",
        ),
        ("41.20", "71.12.2"),
        ("specific_parking_or_garage_project",),
    ),
    ScopeRule(
        "insulation_capacity",
        (
            r"\bкаменн\w*\s+ват\w*|\bтеплоизоляц\w*",
            r"\bпродукц\w*|\bоборудован\w*|\bпроизводств\w*",
        ),
        ("41.20", "46.73"),
        ("specified_insulation_product_and_supply_market",),
    ),
    ScopeRule(
        "marketplace_fulfilment_change",
        (
            r"(?<!\w)(?:FBS|realFBS)(?!\w)",
            r"\bотгруз\w*|\bслот\w*|\bдоставк\w*|\bсклад\w*",
            r"\bOzon\b|\bОзон\b|\bмаркетплейс\w*",
        ),
        ("46.43", "46.90", "47.71"),
        ("uses_marketplace_and_affected_fulfilment_scheme",),
    ),
    ScopeRule(
        "clothing_labelling",
        (
            r"\bмаркиров\w*|\bнемаркирован\w*",
            r"\bодежд\w*|\bлегк\w*\s+промышленност\w*",
        ),
        ("46.42", "47.71", "46.90"),
        ("covered_clothing_category_and_stock_status",),
    ),
    ScopeRule(
        "electronics_labelling",
        (
            r"\bмаркиров\w*|\bперемаркиров\w*",
            r"\bноутбук\w*|\bрадиоэлектрон\w*|\bэлектроник\w*",
        ),
        ("46.51", "46.52", "47.41"),
        ("covered_electronics_and_labelling_operation",),
    ),
    ScopeRule(
        "rail_or_ferry_service",
        (
            r"\bперевоз\w*|\bгруз\w*",
            r"\bпаром\w*|\bжелезнодорож\w*",
            r"\bвозобнов\w*|\bзапуст\w*|\bпрекрат\w*|\bпереправ\w*",
        ),
        ("49.4", "52.29"),
        ("actual_transport_route_and_service_availability",),
    ),
    ScopeRule(
        "vehicle_model_supply",
        (
            r"\bавтомобил\w*|\bкроссовер\w*|\bHAVAL\b|\bАвтоВАЗ\b",
            r"\bсборк\w*|\bпоставк\w*|\bофициальн\w*\s+центр\w*|\bстарт\s+продаж",
        ),
        ("45.11", "45.31.1"),
        ("brand_model_or_compatible_component",),
    ),
    ScopeRule(
        "traceable_eaeu_goods",
        (r"\bпрослеживаем\w*\s+товар\w*", r"\bЕАЭС\b", r"\bдокумент\w*|\bуведомлен\w*"),
        ("46", "52.29"),
        ("covered_list_product_and_actual_eaeu_flow",),
    ),
    ScopeRule(
        "sme_electronic_acceptance",
        (
            r"\b223[-‑– ]?ФЗ\b|\bзакупк\w*\s+у\s+МСП\b",
            r"\bэлектронн\w*",
            r"\bпри[её]м\w*",
        ),
        (),
        ("participation_in_covered_procurement",),
    ),
)


@lru_cache(maxsize=256)
def event_scopes(facts):
    """Use only the exact quotes already accepted by Discovery."""
    matched = []
    for rule in RULES:
        refs = tuple(
            next(
                (ref for ref, quote in facts if re.search(cue, quote, re.IGNORECASE)),
                None,
            )
            for cue in rule.cues
        )
        if all(refs):
            matched.append((rule, tuple(dict.fromkeys(refs))))
    return tuple(matched)


MARKETS = (
    r"белару|белорус|belarus",
    r"казах|kazakh",
    r"армени|армян|armenia",
    r"киргиз|кыргыз|kyrgyz",
    r"кита[йяе]|китайск|china",
    r"вьетнам|vietnam",
    r"узбеки|узбекск|uzbek",
)


def matching_market(scope, quotes, reported):
    if scope == "traceable_eaeu_goods":
        return any(
            re.search(pattern, reported, re.IGNORECASE) for pattern in MARKETS[:4]
        )
    if scope == "cross_border_document_exchange":
        return any(
            re.search(pattern, quotes, re.IGNORECASE)
            and re.search(pattern, reported, re.IGNORECASE)
            for pattern in MARKETS
        )
    return True
