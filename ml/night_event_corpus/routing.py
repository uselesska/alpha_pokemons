"""Deterministic routing of one validated, immutable news version."""

import re
from dataclasses import dataclass
from typing import Literal

from ml.fulltext_recommendations.contracts import News
from ml.fulltext_recommendations.preparation import prepare

ROUTING_VERSION = "night-corpus-routing/2"
LEAD_LIMIT = 2400
MIN_BODY_LENGTH = 200
FRAGMENT_BOUNDARY = re.compile(r"""(?<=[.!?;])[»”"')\]}]*\s+|[\r\n]+""")
POINTS_ABBREVIATION = re.compile(r"\b([пб])\.[ \t]+п\.")
TOPICS = {
    "monetary_policy": r"ключев\w+\s+ставк\w+|процентн\w+\s+ставк\w+|interest rates?",
    "prices": r"инфляц\w*|потребительск\w+\s+цен\w*|inflation|consumer prices",
    "trade_policy": r"пошлин\w*|санкци\w*|эмбарго|tariffs?|sanctions?",
    "currency": r"курс\w*\s+(?:доллар\w*|евро|рубл\w*|юан\w*)|exchange rates?",
    "commodity_prices": r"(?:цен\w*|стоимост\w*)\s+(?:на\s+)?(?:нефт\w*|газ\w*|золот\w*|угл\w*)|(?:oil|gas|gold) prices",
    "labour_market": r"мрот|безработиц\w*|зарплат\w*|unemployment|minimum wage",
    "logistics": r"поставк\w*|грузоперевоз\w*|грузооборот\w*|shipments|freight",
    "regulation": r"лицензи\w*|тарифн\w+\s+коридор\w*|законопроект\w*|banking licen[cs]e",
}
TOPIC_PATTERNS = {
    topic: re.compile(rf"\b(?:{pattern})\b") for topic, pattern in TOPICS.items()
}
CHANGE = re.compile(
    r"\b(?:повыс\w*|сниз\w*|сниж\w*|вырос\w*|выраст\w*|упал\w*|сохран\w*|"
    r"удерж\w*|замедл\w*|ускор\w*|подорож\w*|подешев\w*|"
    r"утверд\w*|одобр\w*|отмен\w*|отозва\w*|ввел\w*|вводит|введен\w*|"
    r"запрет\w*|разреш\w*|возобнов\w*|приостанов\w*|сократ\w*|увелич\w*|"
    r"rose|fell|rais(?:e[sd]?|ing)|cut[s]?|held|approved|revoked|resumed|suspended)\b"
)
MEASURE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*(?:%|(?:процент\w*|рубл\w*|доллар\w*|тонн\w*|"
    r"percent|rubles?|dollars?|tonnes?)\b|п\.\s?п\.|б\.\s?п\.)"
)


@dataclass(frozen=True)
class RoutingDecision:
    source_version: str
    route: Literal["quality_hold", "extract", "light_screen"]
    reasons: tuple[str, ...]


def fast_signals(text, *, require_measure=False, clipped=False):
    signals = set()
    normalized = POINTS_ABBREVIATION.sub(r"\1.п.", text.casefold().replace("ё", "е"))
    fragments = FRAGMENT_BOUNDARY.split(normalized)
    if clipped:
        fragments.pop()
    for fragment in fragments:
        fragment = fragment.strip()
        if fragment.rstrip("»”\"' )]}").endswith("?") or not CHANGE.search(fragment):
            continue
        if require_measure and not MEASURE.search(fragment):
            continue
        signals.update(
            topic
            for topic, pattern in TOPIC_PATTERNS.items()
            if pattern.search(fragment)
        )
    return signals


def assess_publication(news: News) -> RoutingDecision:
    """Quality check and fast screening with no I/O, profiles or inference."""
    prepared = prepare(news)
    version = prepared["source_fingerprint"]
    spans = [span["text"] for span in prepared["spans"]]

    reasons = []
    if news.date_guessed:
        reasons.append("date_guessed")
    if news.text_origin not in {"article", "feed_content"}:
        reasons.append("text_origin_not_full")
    if sum(len(span.strip()) for span in spans) < MIN_BODY_LENGTH:
        reasons.append("prepared_body_too_short")
    if reasons:
        return RoutingDecision(version, "quality_hold", tuple(reasons))

    signals = fast_signals(news.title)
    remaining = LEAD_LIMIT
    for span in spans:
        signals.update(
            fast_signals(
                span[:remaining], require_measure=True, clipped=len(span) > remaining
            )
        )
        remaining -= len(span)
        if remaining <= 0:
            break

    if signals:
        return RoutingDecision(version, "extract", tuple(sorted(signals)))
    return RoutingDecision(version, "light_screen", ("no_fast_signal",))
