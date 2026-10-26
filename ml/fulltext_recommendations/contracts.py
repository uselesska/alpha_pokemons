"""Full-text route; deliberately separate from the frozen title/lead contracts."""

from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from ml.business_analysis_v1.contracts import Role
from ml.news_events_v1.contracts import Assertion, EventType, NewsSnapshot, Strict, Text


class News(Strict):
    schema_version: Literal["news-fulltext/1"]
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*_[0-9a-f]{12}$")
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    url: str
    title: str = Field(min_length=1)
    body: str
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
    def valid_url(cls, value):
        return NewsSnapshot.http_url(value)

    @field_validator("published_at")
    @classmethod
    def valid_date(cls, value):
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError("timezone_required")
        return value

    @model_validator(mode="after")
    def identity(self):
        if not self.id.startswith(self.source_id + "_") or not self.title.strip():
            raise ValueError("source_identity_mismatch")
        return self


class Input(Strict):
    schema_version: Literal["recommendation-input/1"]
    job_id: int = Field(ge=1)
    company_id: str = Field(pattern=r"^U_[0-9]+$")
    role: Role
    pipeline_version: Literal[
        "fulltext-role/1", "fulltext-role-alfa/1", "fulltext-role-alfa/2"
    ]
    news_input_version_id: int = Field(ge=1)
    company_profile_version_id: int = Field(ge=1)
    profile_schema_version: Literal["1.0"]
    news: News
    company_profile: dict


class Fact(Strict):
    field: Literal["title", "body"]
    quote: Text
    assertion_status: Assertion


class Event(Strict):
    schema_version: Literal["fulltext-event/1"]
    status: Literal["ok", "partial", "insufficient_data"]
    event_type: EventType
    assertion_status: Assertion
    subject: Text
    jurisdiction: Text
    temporal_status: Text
    facts: list[Fact] = Field(max_length=12)
    information_gaps: list[Text] = Field(max_length=20)


class Candidate(Strict):
    schema_version: Literal["insight-candidate/2"]
    verification_status: Literal["review_required"]
    company_id: str = Field(pattern=r"^U_[0-9]+$")
    news_id: str = Field(pattern=r"^[a-z][a-z0-9_]*_[0-9a-f]{12}$")
    role: Role
    title: str = Field(min_length=1)
    facts: list[dict] = Field(min_length=1)
    sources: list[dict] = Field(min_length=1)
    ml_payload: dict
