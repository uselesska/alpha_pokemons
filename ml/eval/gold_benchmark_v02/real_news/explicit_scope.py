"""Exact source-to-activity rules for checks with explicit applicability."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ScopeRule:
    name: str
    task: str
    authority: str
    activity: re.Pattern
    directive: re.Pattern


# A rule links the kind of operation explicitly addressed by a verified notice.
# An unknown lot or practice remains the object of the check.
RULES = (
    ScopeRule(
        "drug_lot_withdrawal",
        "stock_or_lot",
        "roszdravnadzor.gov.ru",
        re.compile(r"торговля оптовая фармацевтической продукцией", re.IGNORECASE),
        re.compile(
            r"(?=[^.?!\n]{12,500}(?:[.!?\n]|$))"
            r"(?=[^.?!\n]*\b(?:отзыв\w*|прекращен\w*\s+обращени\w*|остановлен\w*\s+обращени\w*))"
            r"(?=[^.?!\n]*\bсери(?:и|й|ю|я|ям)\s+(?!\d{4}(?:\s|$))\d{5,12}\b)"
            r"[^.?!\n]+",
            re.IGNORECASE,
        ),
    ),
    ScopeRule(
        "food_service_current_sanitary_rules",
        "business_process",
        "rospotrebnadzor.ru",
        re.compile(
            r"деятельность ресторанов и кафе(?: с полным ресторанным обслуживанием.*)?",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?=[^.?!\n]*\bобщепит\w*|[^.?!\n]*\bобщественн\w*\s+питани\w*)"
            r"(?=[^.?!\n]*\b(?:санитарн\w*\s+правил\w*|СанПиН\s+\d))"
            r"(?=[^.?!\n]*\b(?:действу\w*|вступил\w*\s+в\s+силу|разъяснил\w*))"
            r"[^.?!\n]+",
            re.IGNORECASE,
        ),
    ),
)
UNCERTAIN = re.compile(
    r"\b(?:возможн\w*|предлага\w*|планиру\w*|может|могут|проект\w*|отменен\w*|опроверг\w*)\b"
    r"|\bне\s+(?:отзыв\w*|прекращ\w*|действу\w*|вступил\w*)\b",
    re.IGNORECASE,
)
EFFECTIVE = re.compile(r"\b(?:действу(?:ют|ет)|вступил\w*\s+в\s+силу)\b", re.IGNORECASE)
LOCAL_RESTRICTION = re.compile(
    r"\b(?:только|исключительно)\b[^.?!\n]{0,60}\b(?:город\w*|район\w*|регион\w*|област\w*)\b",
    re.IGNORECASE,
)


def exact_scope(event, url, facts, activities):
    """Return one exact scope witness, with the original fact and activity aliases."""
    host = urlsplit(url).hostname or ""
    modality = event["assertion_status"]
    if modality not in {"occurred", "announced"}:
        return None
    all_quotes = " ".join(fact["quote"] for fact in facts.values())
    if LOCAL_RESTRICTION.search(all_quotes):
        return None
    for rule in RULES:
        if host != rule.authority and not host.endswith("." + rule.authority):
            continue
        if rule.name == "food_service_current_sanitary_rules" and not EFFECTIVE.search(
            all_quotes
        ):
            continue
        for activity, row in activities.items():
            if not rule.activity.fullmatch(row["value"].strip()):
                continue
            for fid, fact in facts.items():
                for text in rule.directive.findall(fact["quote"]):
                    literal = text.strip()
                    if modality == "announced" and not re.search(
                        r"\b(?:указан\w*|объявлен\w*)\s+отзыв\w*",
                        literal,
                        re.IGNORECASE,
                    ):
                        continue
                    if (
                        10 <= len(literal) <= 320
                        and fact["quote"].count(literal) == 1
                        and not UNCERTAIN.search(literal)
                    ):
                        return {
                            "rule": rule.name,
                            "task": rule.task,
                            "fact": fid,
                            "anchor": literal,
                            "activity": activity,
                        }
    return None
