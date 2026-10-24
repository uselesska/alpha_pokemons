"""Test-only processors: never configure these for a real worker."""

import time

from radar_ai.workers.processing import ProcessingFailure


def input_payload():
    return {
        "schema_version": "recommendation-input/1",
        "job_id": 1,
        "company_id": "U_1",
        "role": "cfo",
        "pipeline_version": "test/1",
        "news_input_version_id": 1,
        "company_profile_version_id": 1,
        "profile_schema_version": "test-profile/1",
        "company_profile": {"company_id": "U_1", "unknown": None},
        "news": {
            "schema_version": "news-fulltext/1",
            "id": "test_0123456789ab",
            "source_id": "test",
            "url": "https://example.com/news",
            "title": "я" * 2500,
            "body": "Полная статья\n" * 10000 + "Последний абзац важен.",
            "published_at": "2026-10-24T12:00:00Z",
            "date_guessed": False,
            "categories": [],
            "text_origin": "article",
        },
    }


def success(payload, context):
    assert payload["company_profile"]["company_id"] == payload["company_id"]
    assert len(payload["news"]["body"]) > 60000
    assert context.remaining_seconds > 0
    quote = payload["news"]["body"].splitlines()[-1]
    return {
        "outcome": "candidate",
        "candidate": {
            "schema_version": "insight-candidate/2",
            "verification_status": "review_required",
            "company_id": payload["company_id"],
            "news_id": payload["news"]["id"],
            "role": payload["role"],
            "facts": [{"field": "body", "quote": quote}],
            "sources": [{"id": f"news:{payload['news']['id']}", "url": payload["news"]["url"]}],
            "provenance": "test_only",
            "title": payload["news"]["title"],
        },
    }


def insufficient(payload, context):
    return {"outcome": "insufficient_data"}


def transient(payload, context):
    raise ProcessingFailure("provider_timeout", retryable=True)


def broken(payload, context):
    raise RuntimeError("SECRET provider error must not be retained")


def bad_quote(payload, context):
    result = success(payload, context)
    result["candidate"]["facts"][0]["quote"] = "THIS QUOTE IS ABSENT"
    return result


def slow(payload, context):
    time.sleep(10)
    return {"outcome": "not_relevant"}
