"""Company-independent source and model contracts. Offsets are Unicode code points."""

import hashlib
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
    information_gaps: list[str] = Field(max_length=10)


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
        if item.end <= item.start or text[item.start : item.end] != item.quote:
            raise ValueError("quote_offset_mismatch")
        if item.field == "body" and not (span[0] <= item.start < item.end <= span[1]):
            raise ValueError("quote_outside_chunk")


def align_evidence(evidence, news, span):
    """Compute offsets only for uniquely occurring exact quotations; never change text."""
    corrections = []
    for item in evidence:
        text = getattr(news, item.field)
        if item.end > item.start and text[item.start : item.end] == item.quote:
            continue
        left, right = span if item.field == "body" else (0, len(text))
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


def check_event(event, news, span):
    check_evidence(event.facts, news, span)
    quotes = "\n".join(fact.quote for fact in event.facts)
    if event.subject.casefold() not in quotes.casefold():
        raise ValueError("subject_not_in_evidence")
    if event.event_date_text and event.event_date_text not in quotes:
        raise ValueError("date_not_in_evidence")
    # This catches obvious modality contradictions; it is not a semantic verifier.
    hypothetical = re.search(
        r"\b(законопроект\w*|предлага\w*|может|могут|прогноз\w*|ожида\w*|propos\w*|forecast\w*|may|could)\b",
        quotes,
        re.IGNORECASE,
    )
    if event.modality == "occurred" and hypothetical:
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
