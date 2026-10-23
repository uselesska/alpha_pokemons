import json

import httpx
import pytest

from ml.news_events_v1.contracts import Fact, NewsSnapshot
from ml.news_events_v1.extractor import Extractor, ProcessingError


@pytest.mark.parametrize(
    ("mode", "expected"),
    [
        ("timeout", "timeout"),
        ("connection", "connection_error"),
        ("429", "provider_error"),
        ("503", "provider_error"),
    ],
)
def test_single_attempt_timeout_keeps_transport_reason(tmp_path, mode, expected):
    news = NewsSnapshot(
        id="test_0123456789ab",
        source_id="test",
        url="https://example.org/a",
        title="Прогноз роста на 5%",
        published_at="2026-10-23T00:00:00Z",
    )

    def timeout(request):
        if mode == "connection":
            raise httpx.ConnectError("PRIVATE_PROVIDER_MESSAGE")
        if mode in ("429", "503"):
            return httpx.Response(int(mode), text="PRIVATE_PROVIDER_MESSAGE")
        raise httpx.ReadTimeout("PRIVATE_PROVIDER_MESSAGE")

    client = httpx.Client(transport=httpx.MockTransport(timeout))
    with pytest.raises(ProcessingError, match=f"^{expected}$") as error:
        Extractor(tmp_path, run_id="one", max_attempts=1, http=client).process(news)
    assert "PRIVATE_PROVIDER_MESSAGE" not in str(error.value)
    assert error.value.reason == "retry_budget_exhausted"
    assert json.loads((tmp_path / "run-one.json").read_text())["attempts"] == 1
    with pytest.raises(ProcessingError, match="^budget_exhausted$"):
        Extractor(tmp_path, run_id="one", max_attempts=1, http=client).process(news)


def test_generated_schema_is_current():
    from pathlib import Path

    from ml.news_events_v1.contracts import Extraction

    actual = json.loads(
        Path("ml/news_events_v1/extraction.schema.json").read_text(encoding="utf-8")
    )
    assert actual == Extraction.model_json_schema()


def test_numbers_schema_exposes_existing_digit_only_evidence_rule():
    with pytest.raises(ValueError):
        Fact(
            quote="Период четыре года",
            field="title",
            assertion_status="forecast",
            numbers=["четыре года"],
        )
    assert (
        Fact.model_json_schema()["properties"]["numbers"]["items"]["pattern"] == r"\d"
    )


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("not JSON", "json_syntax"),
        ('{"unexpected":"PRIVATE_TEXT"}', "schema_validation"),
        (
            json.dumps(
                {
                    "status": "partial",
                    "event_type": "other",
                    "assertion_status": "forecast",
                    "summary": "Прогноз роста на 5%",
                    "information_gaps": [],
                    "facts": [
                        {
                            "field": "title",
                            "quote": "Прогноз роста на 5%",
                            "assertion_status": "forecast",
                        }
                    ],
                }
            ),
            "information_gaps_required",
        ),
    ],
)
def test_invalid_response_reports_safe_reason_without_changing_public_code(
    tmp_path, content, reason
):
    news = NewsSnapshot(
        id="test_0123456789ab",
        source_id="test",
        url="https://example.org/a",
        title="Прогноз роста на 5%",
        published_at="2026-10-23T00:00:00Z",
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, json={"choices": [{"message": {"content": content}}]}
            )
        )
    )
    with pytest.raises(ProcessingError, match="^invalid_response$") as error:
        Extractor(tmp_path, run_id="reason", http=client).process(news)
    assert error.value.reason == reason
    assert "PRIVATE_TEXT" not in str(error.value) + error.value.reason
