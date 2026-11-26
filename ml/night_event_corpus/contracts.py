"""Company-independent source and model contracts. Offsets are Unicode code points."""

import hashlib
import itertools
import json
import re
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


class News(Strict):
    schema_version: Literal["news-fulltext/1"]
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*_[0-9a-f]{12}$")
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    url: str
    title: str = Field(min_length=1, max_length=10000)
    body: str = Field(max_length=2000000)
    published_at: str
    date_guessed: bool
    categories: list[str]
    text_origin: Literal[
        "unknown", "article", "feed_content", "feed_summary", "title_only"
    ]
    fetch_error: str = ""
    lang: Literal["ru", "en"] = "ru"
    author: str = ""

    @field_validator("url")
    @classmethod
    def url_valid(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or parsed.username
        ):
            raise ValueError("invalid_url")
        return value

    @field_validator("published_at")
    @classmethod
    def date_valid(cls, value):
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError("timezone_required")
        return value


class Evidence(Strict):
    field: Literal["title", "body"]
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1, max_length=4000)


class Light(Strict):
    decision: Literal["PASS", "UNCERTAIN", "SKIP"]
    reason: str = Field(min_length=1, max_length=1500)
    evidence: list[Evidence] = Field(max_length=10)


class Event(Strict):
    category: Literal[
        "monetary_policy",
        "prices",
        "trade",
        "labour",
        "logistics",
        "regulation",
        "corporate",
        "other",
    ]
    subject: str = Field(min_length=1, max_length=300)
    modality: Literal[
        "occurred", "announced", "proposed", "forecast", "opinion", "uncertain"
    ]
    # An exact date expression from evidence, never an inferred occurrence date.
    event_date_text: str | None
    facts: list[Evidence] = Field(min_length=1, max_length=12)
    uncertainty: list[str] = Field(max_length=10)


class Extraction(Strict):
    status: Literal["ok", "insufficient_data"]
    events: list[dict] = Field(max_length=30)
    information_gaps: list[str] = Field(default_factory=list, max_length=10)


def chunks(news, size=6000, overlap=600):
    if size <= overlap or overlap < 0:
        raise ValueError("invalid_chunk_config")
    body = news.body
    if not body:
        return [(0, 0)]
    return [
        (start, min(start + size, len(body)))
        for start in range(0, len(body), size - overlap)
    ]


def check_evidence(evidence, news, span):
    for item in evidence:
        text = getattr(news, item.field)
        if (
            not 0 <= item.start < item.end <= len(text)
            or text[item.start : item.end] != item.quote
        ):
            raise ValueError("quote_offset_mismatch")
        if item.field == "body" and not (span[0] <= item.start < item.end <= span[1]):
            raise ValueError("quote_outside_chunk")


def align_evidence(evidence, news, span):
    """Compute offsets only for uniquely occurring exact quotations; never change text."""
    corrections = []
    for item in evidence:
        text = getattr(news, item.field)
        left, right = span if item.field == "body" else (0, len(text))
        if (
            left <= item.start < item.end <= right
            and text[item.start : item.end] == item.quote
        ):
            continue
        matches = list(re.finditer(re.escape(item.quote), text[left:right]))
        if len(matches) != 1:
            raise ValueError("quote_missing_or_ambiguous")
        start = left + matches[0].start()
        end = left + matches[0].end()
        corrections.append(
            {
                "field": item.field,
                "reported": [item.start, item.end],
                "computed": [start, end],
                "quote_hash": digest(item.quote),
            }
        )
        item.start, item.end = start, end
    return corrections


WORDS = re.compile(r"[а-яё]+", re.IGNORECASE)
CASE_ENDINGS = {
    "",
    "ь",
    "а",
    "я",
    "у",
    "ю",
    "е",
    "и",
    "ы",
    "ом",
    "ем",
    "ая",
    "яя",
    "ой",
    "ей",
    "ую",
    "юю",
    "ого",
    "ему",
    "ому",
}
HYPOTHETICAL = re.compile(
    r"\b(законопроект\w*|предлага\w*|может|могут|прогноз\w*|ожида\w*|propos\w*|forecast\w*|may|could)\b",
    re.IGNORECASE,
)
COMPLETED_ACTION = re.compile(
    r"\b(?:запустил[аи]?|открыл[аи]?|вступил[аи]?\s+в\s+силу|ввели|введено|"
    r"сообщил[аои]?\s+об\s+ограничении\s+движения)\b",
    re.IGNORECASE,
)
SECONDARY_MODALITY = re.compile(
    r"^(?:первоначально\s+)?(?:окончание|снятие|завершение)\b.*\bожида\w*"
    r"|^клиенты\b.*\bмогут\s+(?:подключ|польз|обмен|пода|отправ)\w*",
    re.IGNORECASE,
)


def same_case_variant(left, right):
    left, right = left.casefold(), right.casefold()
    if left == right:
        return True
    for end in CASE_ENDINGS:
        if not left.endswith(end):
            continue
        root = left[: len(left) - len(end)]
        if (
            len(root) >= 5
            and right.startswith(root)
            and right[len(root) :] in CASE_ENDINGS
        ):
            return True
    return False


def repair_event_anchors(event, news, span):
    """Recover uniquely grounded spans without changing their source text."""
    corrections = []
    quotes = "\n".join(fact.quote for fact in event.facts)
    sources = {"title": (0, news.title), "body": (span[0], news.body[slice(*span)])}
    for name in ("subject", "event_date_text"):
        value = getattr(event, name)
        if not value or value.casefold() in quotes.casefold():
            continue
        matches = [
            (field, base + match.start(), match[0])
            for field, (base, text) in sources.items()
            for match in re.finditer(
                r"(?<!\w)" + re.escape(value) + r"(?!\w)", text, re.IGNORECASE
            )
        ]
        if name == "event_date_text":
            nearby = []
            for field, start, literal in matches:
                base, text = sources[field]
                breaks = [
                    base,
                    *(base + m.end() for m in re.finditer(r"(?<=[.!?])\s+|\n", text)),
                    base + len(text),
                ]
                if any(
                    left <= start < right
                    and any(
                        fact.field == field and fact.start < right and fact.end > left
                        for fact in event.facts
                    )
                    for left, right in itertools.pairwise(breaks)
                ):
                    nearby.append((field, start, literal))
            matches = nearby
        if len(matches) == 1 and len(event.facts) < 12:
            field, start, literal = matches[0]
            event.facts.append(
                Evidence(
                    field=field, start=start, end=start + len(literal), quote=literal
                )
            )
        elif name == "subject" and not matches:
            subject = value
            locality = re.fullmatch(r"(.+?)\s+в\s+([А-ЯЁ][а-яё]+)", subject)
            if locality and re.search(
                r"(?<!\w)" + re.escape(locality[2]) + r"(?!\w)", quotes, re.IGNORECASE
            ):
                subject = locality[1]
            words = subject.split()
            if len(words) < 2 or not all(WORDS.fullmatch(word) for word in words):
                continue
            variants = {
                match[1]
                for fact in event.facts
                for match in re.finditer(
                    r"(?=(\b[а-яё]+(?:[ ]+[а-яё]+){" + str(len(words) - 1) + r"}\b))",
                    fact.quote,
                    re.IGNORECASE,
                )
                if all(
                    same_case_variant(a, b)
                    for a, b in zip(words, match[1].split(), strict=True)
                )
            }
            if not variants:
                continue
            literal = min(
                variants, key=lambda variant: (quotes.index(variant), variant)
            )
            if not all(
                all(
                    same_case_variant(a, b)
                    for a, b in zip(literal.split(), variant.split(), strict=True)
                )
                for variant in variants
            ):
                continue
        else:
            continue
        setattr(event, name, literal)
        corrections.append({"field": name, "reported": value, "exact": literal})
    if event.category == "regulation" and event.modality == "occurred":
        published = re.search(
            r"\bопубликова\w*\s+(?:постановлени|приказ|закон)\w*", quotes, re.IGNORECASE
        )
        effective = re.search(
            r"\b(?:вступил\w*\s+в\s+силу|начал\w*\s+действовать|действу(?:ет|ют))\b",
            quotes,
            re.IGNORECASE,
        )
        if published and not effective:
            event.modality = "announced"
            corrections.append(
                {"field": "modality", "reported": "occurred", "exact": "announced"}
            )
    return corrections


def check_event(event, news, span):
    check_evidence(event.facts, news, span)
    quotes = "\n".join(fact.quote for fact in event.facts)
    if not any(
        event.subject.casefold() in fact.quote.casefold() for fact in event.facts
    ):
        raise ValueError("subject_not_in_evidence")
    if event.event_date_text and not any(
        event.event_date_text in fact.quote for fact in event.facts
    ):
        raise ValueError("date_not_in_evidence")
    if event.modality == "occurred" and HYPOTHETICAL.search(quotes):
        clauses = re.split(r"(?<=[.!?;])\s+|\n", quotes)
        supported_action = any(
            COMPLETED_ACTION.search(c) and not HYPOTHETICAL.search(c) for c in clauses
        )
        conditional = [c.strip() for c in clauses if HYPOTHETICAL.search(c)]
        if not supported_action or not all(
            SECONDARY_MODALITY.search(c) for c in conditional
        ):
            raise ValueError("modality_needs_review")


def event_key(event, news, version_id):
    # Merge only identical whole publications, on the same known publication day,
    # with the exact same fact text and interpretation. Everything else stays separate.
    day = datetime.fromisoformat(news.published_at).date().isoformat()
    return digest(
        {
            "algorithm": "exact-publication/1",
            "title": news.title,
            "body": news.body,
            "day": day,
            "unknown_date_source": version_id if news.date_guessed else None,
            "category": event.category,
            "subject": event.subject,
            "modality": event.modality,
            "date": event.event_date_text,
            "facts": sorted({(f.field, f.quote) for f in event.facts}),
        }
    )
