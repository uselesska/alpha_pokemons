"""event-scope/1: who in the economy an event touches, once per event.

The model names affected activities as OKVED-2 codes with a role, a channel and
the event facts that support them. It never sees company profiles and never
assigns companies: matching to the portfolio is deterministic code.
"""

from typing import Annotated, Literal

from pydantic import Field

from ml.news_events_v1.contracts import Strict, Text

Short = Annotated[str, Field(min_length=1, max_length=300)]

Breadth = Literal["economy_wide", "multi_sector", "sector", "niche", "company_specific"]
AffectedRole = Literal[
    "producer",
    "seller",
    "buyer",
    "importer",
    "exporter",
    "carrier",
    "service_provider",
    "regulated_subject",
    "competitor",
    "lender_or_lessor",
    "operator",
]
Channel = Literal[
    "price",
    "cost",
    "demand",
    "supply",
    "regulation",
    "logistics",
    "financing",
    "competition",
]


class Affected(Strict):
    okved: str = Field(pattern=r"^\d{2}(?:\.\d{1,2}(?:\.\d{1,2})?)?$")
    role: AffectedRole
    channel: Channel
    mechanism: Short
    fact_ids: list[int] = Field(min_length=1, max_length=12)


class EventScope(Strict):
    schema_version: Literal["event-scope/1"]
    breadth: Breadth
    affected: list[Affected] = Field(max_length=6)
    goods: list[Short] = Field(max_length=8)
    geography: list[Short] = Field(max_length=6)
    gaps: list[Text] = Field(max_length=10)
