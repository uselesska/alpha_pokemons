"""Bind affected OKVED sectors to observed company exposures, never to guesses.

Light (or a rule) says which economic sectors an event affects. This module checks,
per company profile, whether an observed aggregate links the company to such a
sector: its own registered activity code, or a material share of its observed
payments from customers / to suppliers in that division. Each binding becomes an
explicit company feature with its own ID and provenance, so the existing Semantic
can cite it, reject it, or ask for more evidence.

Payment shares are computed against ALL observed flows of that direction. The
profile's `sector_exposures` are shares of the small "external_confirmed" subset;
in the sample the known sector covers a median of about 7% of all flows, so a
"100%" there can mean one counterparty and a few percent of the money.
"""

from dataclasses import dataclass, field

# Two-digit OKVED-2 divisions with short names, for validation and readable evidence.
OKVED_DIVISIONS = {
    "01": "растениеводство и животноводство",
    "02": "лесоводство и лесозаготовки",
    "03": "рыболовство и рыбоводство",
    "05": "добыча угля",
    "06": "добыча нефти и природного газа",
    "07": "добыча металлических руд",
    "08": "добыча прочих полезных ископаемых",
    "09": "услуги в области добычи полезных ископаемых",
    "10": "производство пищевых продуктов",
    "11": "производство напитков",
    "12": "производство табачных изделий",
    "13": "производство текстильных изделий",
    "14": "производство одежды",
    "15": "производство кожи и изделий из кожи",
    "16": "обработка древесины и производство изделий из дерева",
    "17": "производство бумаги и бумажных изделий",
    "18": "полиграфическая деятельность",
    "19": "производство кокса и нефтепродуктов",
    "20": "производство химических веществ и продуктов",
    "21": "производство лекарственных средств",
    "22": "производство резиновых и пластмассовых изделий",
    "23": "производство прочей неметаллической минеральной продукции",
    "24": "металлургическое производство",
    "25": "производство готовых металлических изделий",
    "26": "производство компьютеров, электронных и оптических изделий",
    "27": "производство электрического оборудования",
    "28": "производство машин и оборудования",
    "29": "производство автотранспортных средств",
    "30": "производство прочих транспортных средств",
    "31": "производство мебели",
    "32": "производство прочих готовых изделий",
    "33": "ремонт и монтаж машин и оборудования",
    "35": "обеспечение электроэнергией, газом и паром",
    "36": "забор, очистка и распределение воды",
    "37": "сбор и обработка сточных вод",
    "38": "сбор, обработка и утилизация отходов",
    "39": "рекультивация и ликвидация загрязнений",
    "41": "строительство зданий",
    "42": "строительство инженерных сооружений",
    "43": "специализированные строительные работы",
    "45": "торговля и ремонт автотранспортных средств",
    "46": "оптовая торговля",
    "47": "розничная торговля",
    "49": "сухопутный и трубопроводный транспорт",
    "50": "водный транспорт",
    "51": "воздушный и космический транспорт",
    "52": "складское хозяйство и вспомогательная транспортная деятельность",
    "53": "почтовая связь и курьерская деятельность",
    "55": "временное проживание",
    "56": "общественное питание",
    "58": "издательская деятельность",
    "59": "производство кино, видео и звукозаписей",
    "60": "телерадиовещание",
    "61": "телекоммуникации",
    "62": "разработка программного обеспечения",
    "63": "информационные технологии",
    "64": "финансовые услуги",
    "65": "страхование и пенсионное обеспечение",
    "66": "вспомогательная деятельность в финансах и страховании",
    "68": "операции с недвижимым имуществом",
    "69": "право и бухгалтерский учёт",
    "70": "головные офисы и консультирование по управлению",
    "71": "архитектура, инженерные изыскания и испытания",
    "72": "научные исследования и разработки",
    "73": "реклама и исследование рынка",
    "74": "прочая профессиональная и техническая деятельность",
    "75": "ветеринарная деятельность",
    "77": "аренда и лизинг",
    "78": "трудоустройство и подбор персонала",
    "79": "туристические агентства и туроператоры",
    "80": "обеспечение безопасности",
    "81": "обслуживание зданий и территорий",
    "82": "административно-хозяйственная деятельность",
    "84": "государственное управление",
    "85": "образование",
    "86": "здравоохранение",
    "87": "уход с обеспечением проживания",
    "88": "социальные услуги без обеспечения проживания",
    "90": "творческая деятельность и искусство",
    "91": "библиотеки, архивы, музеи",
    "92": "азартные игры",
    "93": "спорт, отдых и развлечения",
    "94": "общественные организации",
    "95": "ремонт компьютеров и предметов личного потребления",
    "96": "прочие персональные услуги",
    "97": "домашние хозяйства как работодатели",
    "98": "домашние хозяйства, производство для себя",
    "99": "экстерриториальные организации",
}

MIN_PAYMENT_SHARE = 0.2
MIN_COUNTERPARTIES = 2
SIDES = {
    "incoming": ("customers", "Входящие платежи от компаний"),
    "outgoing": ("suppliers", "Исходящие платежи компаниям"),
}


def valid_okved(code):
    parts = code.split(".")
    return (
        len(parts) <= 3
        and all(p.isdigit() for p in parts)
        and len(parts[0]) == 2
        and all(1 <= len(p) <= 2 for p in parts[1:])
        and parts[0] in OKVED_DIVISIONS
    )


def activity_matches(affected, registered):
    """Hierarchical OKVED prefix: 01.1 covers 01.11 and 01.13.1, not 01.21."""
    registered = registered.strip()
    if registered == affected or registered.startswith(affected + "."):
        return True
    # Group 01.1 contains class 01.11: same dotted prefix continued by a digit.
    rest = registered[len(affected) :]
    return "." in affected and registered.startswith(affected) and rest[:1].isdigit()


@dataclass(frozen=True)
class PaymentExposure:
    side: str
    division: str
    share_of_all: float
    counterparties: int
    known_sector_coverage: float
    feature: dict = field(compare=False)


def payment_exposures(
    profile, *, min_share=MIN_PAYMENT_SHARE, min_counterparties=MIN_COUNTERPARTIES
):
    """Material counterparty-sector shares measured against all observed flows."""
    uid = profile["company_id"]
    payments = profile["derived"]["payments"]
    provenance = profile["provenance"]["derived"]["payments"]
    result = []
    for side, (role, label) in SIDES.items():
        data = payments.get(side) or {}
        total = (data.get("all_observed") or {}).get("amount") or 0
        if total <= 0:
            continue
        rows = [
            r
            for r in data.get("candidate_external_sector_exposures") or []
            if r.get("division") in OKVED_DIVISIONS and r.get("amount")
        ]
        coverage = sum(r["amount"] for r in rows) / total
        for row in rows:
            share = row["amount"] / total
            if share < min_share or row.get("counterparties", 0) < min_counterparties:
                continue
            path = f"derived.payments.{side}.division.{row['division']}"
            value = (
                f"{label} раздела ОКВЭД {row['division']} "
                f"({OKVED_DIVISIONS[row['division']]}): {share * 100:.0f}% всех "
                f"наблюдаемых {'входящих' if side == 'incoming' else 'исходящих'} "
                f"платежей, контрагентов: {row['counterparties']}. Отрасль известна "
                f"для {coverage * 100:.0f}% суммы; единицы и период не подтверждены; "
                "платёж не доказывает договор, товар или текущие отношения."
            )
            result.append(
                PaymentExposure(
                    side=role,
                    division=row["division"],
                    share_of_all=round(share, 4),
                    counterparties=row["counterparties"],
                    known_sector_coverage=round(coverage, 4),
                    feature={
                        "id": f"profile:{uid}:{path}",
                        "path": path,
                        "value": value,
                        "source": {**provenance, "column": path},
                        "observed_active": None,
                    },
                )
            )
    return result


def bind(affected_sectors, profile, *, observed_features, **thresholds):
    """Return the observed links between a company and the affected sectors.

    `observed_features` are the existing Semantic features of this company; an
    activity binding cites the existing MAINOKVED_CODE feature instead of a new one.
    """
    uid = profile["company_id"]
    registered = profile["raw"]["MAINOKVED_CODE"].strip()
    code_feature = next(
        (f for f in observed_features if f["path"] == "raw.MAINOKVED_CODE"), None
    )
    payments = payment_exposures(profile, **thresholds)
    bound = []
    for sector in affected_sectors:
        code = sector["okved"]
        if not valid_okved(code):
            raise ValueError("invalid_okved_code")
        base = {
            "okved": code,
            "effect_on": sector["effect_on"],
            "direction": sector["direction"],
            "company_id": uid,
        }
        if code_feature and registered and activity_matches(code, registered):
            bound.append(
                {
                    **base,
                    "link": "own_activity",
                    "granularity": "exact_or_parent_code",
                    "feature": code_feature,
                    "share_of_all": None,
                }
            )
        for exposure in payments:
            # Payments are known per division only. A class-level sector (46.71 fuel)
            # inside a broad division (46, all wholesale) is not reached by "payments
            # to division 46": in the second live run Semantic rejected exactly these
            # links. Bind payments only when the affected sector is a whole division.
            if code != exposure.division:
                continue
            bound.append(
                {
                    **base,
                    "link": exposure.side,
                    "granularity": "division",
                    "feature": exposure.feature,
                    "share_of_all": exposure.share_of_all,
                }
            )
    return bound


def portfolio_activities(profiles, **thresholds):
    """Anonymous portfolio composition for Light: activity classes and payment sectors.

    Only OKVED codes, their registered names and company counts; no IDs, names,
    regions or amounts. Light uses it to name sectors at a level the bank's clients
    can actually be matched on, not to fit a mechanism to the list.
    """
    activities, names = {}, {}
    for profile in profiles:
        code = ".".join(profile["raw"]["MAINOKVED_CODE"].strip().split(".")[:2])
        if not valid_okved(code):
            continue
        activities[code] = activities.get(code, 0) + 1
        names.setdefault(code, profile["raw"]["MAINOKVED_NAME"].strip())
    sides = {"customers": {}, "suppliers": {}}
    for profile in profiles:
        for exposure in payment_exposures(profile, **thresholds):
            side = sides[exposure.side]
            side[exposure.division] = side.get(exposure.division, 0) + 1
    return {
        "registered_activities": [
            {"okved": code, "name": names[code], "companies": count}
            for code, count in sorted(activities.items(), key=lambda x: (-x[1], x[0]))
        ],
        "material_counterparty_divisions": {
            side: [
                {"okved": d, "name": OKVED_DIVISIONS[d], "companies": n}
                for d, n in sorted(rows.items(), key=lambda x: (-x[1], x[0]))
            ]
            for side, rows in sides.items()
        },
    }
