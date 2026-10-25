import json
from pathlib import Path
from threading import Event

import pytest
from fakes.recommendations import input_payload
from pydantic import ValidationError

from radar_ai.storage.recommendations import LeaseLost
from radar_ai.workers.contracts import ProcessingResult, RecommendationInput
from radar_ai.workers.processing import ProcessingFailure, WorkerStopping, process_job
from radar_ai.workers.recommendations import WorkerSettings, main


def test_contract_keeps_full_text_and_matches_shared_schema():
    payload = input_payload()
    job = RecommendationInput.model_validate(payload)
    assert job.model_dump(exclude_unset=True) == payload
    root = Path(__file__).resolve().parents[4]
    news_schema = json.loads((root / "contracts/schemas/news-fulltext.schema.json").read_text())
    schema = json.loads((root / "contracts/schemas/recommendation-input.schema.json").read_text())
    assert set(schema["required"]) <= payload.keys() <= schema["properties"].keys()
    assert set(news_schema["required"]) <= payload["news"].keys() <= news_schema["properties"].keys()
    assert payload["role"] in schema["properties"]["role"]["enum"]
    assert "maxLength" not in news_schema["properties"]["body"]
    assert len(job.news.body) > 60000
    payload["company_profile"]["company_id"] = "U_2"
    with pytest.raises(ValidationError):
        RecommendationInput.model_validate(payload)


def test_processor_receives_last_paragraph_and_role():
    job = RecommendationInput.model_validate(input_payload())
    result = process_job(
        job, spec="fakes.recommendations:success", timeout=5, heartbeat_seconds=1, renew=lambda: None, stop=Event()
    )
    assert result.candidate["facts"][0]["quote"] == "Последний абзац важен."
    assert result.candidate["role"] == "cfo"


@pytest.mark.parametrize(
    "processor,code",
    [("bad_quote", "invalid_result"), ("broken", "processor_error"), ("transient", "provider_timeout")],
)
def test_processor_errors_are_sanitized(processor, code):
    with pytest.raises(ProcessingFailure) as error:
        process_job(
            RecommendationInput.model_validate(input_payload()),
            spec=f"fakes.recommendations:{processor}",
            timeout=5,
            heartbeat_seconds=1,
            renew=lambda: None,
            stop=Event(),
        )
    assert str(error.value) == code
    assert "SECRET" not in str(error.value)
    assert error.value.retryable == (processor == "transient")


def test_processor_timeout_renews_lease_and_kills_child():
    renewed = []
    with pytest.raises(ProcessingFailure, match="processor_timeout"):
        process_job(
            RecommendationInput.model_validate(input_payload()),
            spec="fakes.recommendations:slow",
            timeout=0.8,
            heartbeat_seconds=0.1,
            renew=lambda: renewed.append(True),
            stop=Event(),
        )
    assert renewed


def test_lost_lease_and_shutdown_stop_processing():
    def lost():
        raise LeaseLost()

    job = RecommendationInput.model_validate(input_payload())
    with pytest.raises(LeaseLost):
        process_job(job, spec="fakes.recommendations:slow", timeout=5, heartbeat_seconds=0.1, renew=lost, stop=Event())
    stop = Event()
    stop.set()
    with pytest.raises(WorkerStopping):
        process_job(
            job, spec="fakes.recommendations:slow", timeout=5, heartbeat_seconds=1, renew=lambda: None, stop=stop
        )


def test_no_processor_does_not_claim_jobs(monkeypatch, caplog):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:SECRET@localhost/db")
    monkeypatch.setenv("ML_PROCESSOR", "")
    monkeypatch.setenv("ML_PIPELINE_VERSION", "")
    assert main(["--once"]) == 2
    assert "SECRET" not in caplog.text
    assert "worker_configuration_error" in caplog.text


def test_outcome_and_heartbeat_configuration():
    with pytest.raises(ValidationError):
        ProcessingResult(outcome="candidate")
    with pytest.raises(ValidationError):
        WorkerSettings(
            database_url="unused",
            ml_processor="module:process",
            ml_pipeline_version="v1",
            worker_lease_seconds=3,
            worker_heartbeat_seconds=2,
        )


@pytest.mark.parametrize(
    "link", ["https://@example.com/news", "https://user:password@example.com/news", "file:///tmp/news"]
)
def test_news_rejects_credentials_and_non_http_urls(link):
    payload = input_payload()
    payload["news"]["url"] = link
    with pytest.raises(ValidationError):
        RecommendationInput.model_validate(payload)
