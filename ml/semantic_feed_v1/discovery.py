"""Explainable broad recovery of research pairs, never an acceptance decision."""

import re

from ml.company_event_matching_v1.matching import checked, make_candidate, rank
from ml.company_event_matching_v1.quality import feature
from ml.company_profiles_v1.contracts import validate

VERSION = "discovery/1"
EVIDENCE_VERSION = "discovery/2"
# shortcut: reviewed lexical families only; extend with missed-pair fixtures, not invented exposures.
SUBJECTS = {
    "fuel": r"\b(?:нефт\w*|топлив\w*|дизел\w*|бензин\w*|oil|diesel|fuel)",
    "gas": r"\b(?:газ\w*|gas)",
    "gold": r"\b(?:золот\w*|gold)",
    "steel": r"\b(?:стал\w*|сталь\w*|металлург\w*|прокат\w*|steel)",
    "coal": r"\b(?:угол\w*|угл\w*|coal)",
    "construction": r"\b(?:строител\w*|строй\w*|construction)",
    "agriculture": r"\b(?:зерн\w*|пшениц\w*|сельскохозяй\w*|аграр\w*|grain)",
    "food": r"\b(?:пищев\w*|продовольств\w*|food)",
    "transport": r"\b(?:перевоз\w*|транспорт\w*|логист\w*|transport|logistics)",
    "electricity": r"\b(?:электроэнерг\w*|электроснабж\w*|electricity)",
    "pharma": r"\b(?:фармацевт\w*|лекарств\w*|pharma\w*)",
    "chemicals": r"\b(?:химическ\w*|удобрен\w*|chemical\w*|fertiliz\w*)",
    "it": r"\b(?:программ\w*|информационн\w*|software)",
    "real_estate": r"\b(?:недвижим\w*|real estate)",
}
MISSING = {
    "key_rate": [
        "Relevant financing/deposit jurisdiction, currency and contract terms",
        "Actual policy/forecast content; publication alone is not a rate decision",
    ],
    "labour_market": [
        "Applicable employer measure and workforce jurisdiction",
        "Affected employee contracts and pay; forecast is not enacted law",
    ],
    "commodity_prices": [
        "Specific commodity/grade/market and company contract/pricing exposure"
    ],
    "regulation": [
        "Company is a subject/user of the specific regulated activity or service"
    ],
    "corporate": ["Verified relationship to the named corporate entity"],
}


def discover(profile, events, news_by_id, *, version=VERSION) -> list[dict]:
    """Return all supported discovery pairs, sorted by priority; no hidden top-K."""
    if version not in (VERSION, EVIDENCE_VERSION):
        raise ValueError("unsupported discovery version")
    subjects = SUBJECTS
    if version == EVIDENCE_VERSION:
        # A saved fish-assortment case proves the missing lexical research seam.
        subjects = {**SUBJECTS, "fish": r"\b(?:рыб\w*|fish\w*)"}
    validate(profile)
    if profile["raw"]["SYNTHETIC_U"] != profile["company_id"]:
        raise ValueError("company identity mismatch")
    if profile["quality"]["raw_id_conflict"]:
        return []
    baseline = {c["news_id"]: c for c in rank(profile, events, news_by_id)}
    candidates = {}
    for event in events:
        news = news_by_id[event.news_id]
        checked(event, news)
        if event.status == "insufficient_data":
            continue
        features = {
            f["path"]: dict(f)
            for f in baseline.get(event.news_id, {}).get("matched_features", [])
        }
        reasons = sorted({f["rule"] for f in features.values()})
        matches = []
        fields = []
        if event.event_type == "labour_market":
            fields = ["AMOUNT_WORKERS_FNS_GRADATION", "AMOUNT_WORKERS_SPARK_GRADATION"]
        if event.event_type == "key_rate":
            fields = [
                field
                for field in (
                    "CL_PRODUCT_LOA_MARK",
                    "CL_PRODUCT_LEA_MARK",
                    "CL_PRODUCT_DEP_MARK",
                    "FACTORING_MARK",
                )
                if profile["derived"]["products"][field] is True
            ]
        for field in fields:
            if profile["raw"][field].strip():
                features["raw." + field] = feature(
                    profile, field, "event_type_observed_feature", 10
                )
                reasons.append("event_type_observed_feature")
        for subject, pattern in subjects.items():
            if not re.search(pattern, profile["raw"]["MAINOKVED_NAME"], re.IGNORECASE):
                continue
            refs = [
                f"{event.source_ref}:fact:{i}"
                for i, fact in enumerate(event.facts)
                if re.search(pattern, fact.quote, re.IGNORECASE)
            ]
            if refs:
                reasons.append("subject_activity:" + subject)
                features["raw.MAINOKVED_NAME"] = feature(
                    profile, "MAINOKVED_NAME", "subject_activity", 25
                )
                matches.append({"subject": subject, "event_evidence_refs": refs})
        # Trade geography is useful for discovery for any event type, never proof of financing or goods.
        if profile["derived"]["fts"]["flag"] is True:
            countries = {
                c.casefold() for c in profile["derived"]["fts"]["reported_countries"]
            }
            tags = [
                t
                for t in event.tag_evidence
                if t.kind == "countries" and t.value.casefold() in countries
            ]
            if tags:
                reasons.append("reported_trade_country")
                for field in ("FTS_FLAG", "FTS_COUNTRY_NAME"):
                    features["raw." + field] = feature(
                        profile, field, "reported_trade_country", 10
                    )
                matches.append(
                    {
                        "subject": "reported_trade_country",
                        "event_evidence_refs": [
                            f"{event.source_ref}:fact:{i}"
                            for i, fact in enumerate(event.facts)
                            if any(
                                t.field == fact.field and t.quote in fact.quote
                                for t in tags
                            )
                        ],
                    }
                )
        if not features:
            continue
        card = make_candidate(profile, event, news, features)
        missing = list(MISSING.get(event.event_type, []))
        if any(
            f["rule"] in ("reported_trade_country", "trade_country")
            for f in features.values()
        ):
            missing.append(
                "FTS country does not establish goods, route, currency or foreign financing"
            )
        missing.extend(event.information_gaps)
        missing.append(
            "Confirmed economic bridge and actual company exposure remain to be checked"
        )
        priority = min(100, sum(f["weight"] for f in features.values()))
        card.update(
            schema_version="discovery-pair/1",
            discovery_version=version,
            pair_id=f"{profile['company_id']}:{card['event_id']}",
            reasons=sorted(set(reasons)),
            discovery_reasons=sorted(set(reasons)),
            subject_matches=matches,
            event_evidence=[
                {
                    "source_ref": f"{event.source_ref}:fact:{i}",
                    "field": fact.field,
                    "quote": fact.quote,
                    "assertion_status": fact.assertion_status,
                }
                for i, fact in enumerate(event.facts)
            ],
            missing_evidence=list(dict.fromkeys(missing)),
            priority=priority,
            priority_meaning="relative review priority; not probability or acceptance",
            applicability="research_candidate",
        )
        candidates.setdefault(card["pair_id"], card)
    return sorted(candidates.values(), key=lambda c: (-c["priority"], c["pair_id"]))
