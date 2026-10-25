"""Full-text worker boundary; legacy title+lead extractors need an explicit new adapter."""

from datetime import datetime
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Role = Literal["owner", "ceo", "cfo", "chief_accountant", "treasurer"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class FullTextNews(Strict):
    schema_version: Literal["news-fulltext/1"]
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*_[0-9a-f]{12}$")
    source_id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    url: str
    title: str = Field(pattern=r"\S")
    body: str  # No 500/60000-character truncation.
    published_at: str
    date_guessed: bool
    lang: Literal["ru", "en"] | None = None
    author: str = ""
    categories: list[str]
    text_origin: Literal["unknown", "article", "feed_content", "feed_summary", "title_only"]
    fetch_error: str = ""

    @field_validator("url")
    @classmethod
    def valid_url(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme not in ("http", "https")
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("absolute HTTP URL required")
        return value

    @field_validator("lang", mode="before")
    @classmethod
    def nonnull_language(cls, value):
        if value is None:
            raise ValueError("omit unknown language instead of null")
        return value

    @field_validator("published_at")
    @classmethod
    def aware_date(cls, value):
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError("timezone required")
        return value

    @model_validator(mode="after")
    def source_identity(self):
        if not self.id.startswith(self.source_id + "_"):
            raise ValueError("source identity mismatch")
        return self


class RecommendationInput(Strict):
    schema_version: Literal["recommendation-input/1"]
    job_id: int = Field(ge=1)
    company_id: str = Field(pattern=r"^U_[0-9]+$")
    role: Role
    pipeline_version: str = Field(pattern=r"\S")
    news_input_version_id: int = Field(ge=1)
    company_profile_version_id: int = Field(ge=1)
    profile_schema_version: str = Field(pattern=r"\S")
    news: FullTextNews
    company_profile: dict[str, Any]

    @model_validator(mode="after")
    def matching_company(self):
        if self.company_profile.get("company_id") != self.company_id:
            raise ValueError("profile belongs to another company")
        return self


class ProcessingResult(Strict):
    outcome: Literal["candidate", "not_relevant", "insufficient_data"]
    candidate: dict[str, Any] | None = None

    @model_validator(mode="after")
    def matching_outcome(self):
        if (self.outcome == "candidate") != (self.candidate is not None):
            raise ValueError("candidate outcome mismatch")
        return self

    def validate_for(self, job: RecommendationInput):
        """Check source identity and verbatim evidence before storing a review candidate.

        Processor still owns its full ML schema, profile feature evidence and semantics.
        No output from this boundary is a published Insight.
        """
        if self.candidate is None:
            return self
        card = self.candidate
        expected = {
            "schema_version": "insight-candidate/2",
            "verification_status": "review_required",
            "company_id": job.company_id,
            "news_id": job.news.id,
        }
        if any(card.get(key) != value for key, value in expected.items()):
            raise ValueError("candidate source mismatch")
        if card.get("role") != job.role:
            raise ValueError("candidate role mismatch")
        if not isinstance(card.get("title"), str) or not card["title"].strip():
            raise ValueError("candidate title required")
        facts = card.get("facts")
        if not isinstance(facts, list) or not facts:
            raise ValueError("candidate requires supported facts")
        for fact in facts:
            if not isinstance(fact, dict) or fact.get("field") not in ("title", "body"):
                raise ValueError("full-text fact must cite title or body")
            quote = fact.get("quote")
            if not isinstance(quote, str) or not quote.strip() or quote not in getattr(job.news, fact["field"]):
                raise ValueError("quote absent from full-text input")
        sources = card.get("sources")
        if not isinstance(sources, list) or not any(
            isinstance(source, dict) and source.get("id") == f"news:{job.news.id}" and source.get("url") == job.news.url
            for source in sources
        ):
            raise ValueError("original news source required")
        return self
