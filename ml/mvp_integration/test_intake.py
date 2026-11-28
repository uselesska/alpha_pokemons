"""Source reuse regressions against temporary PostgreSQL schemas, without LLM calls."""

import os
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import make_conninfo
from psycopg.types.json import Jsonb

from ml.mvp_integration import http_api, intake, test_publisher
from ml.mvp_integration.publisher import publish
from ml.semantic_feed_v1.semantic import fingerprint

# Reuse the migrated database and verified synthetic candidate fixture.
prepared = test_publisher.prepared


def save_version(conn, news):
    conn.execute(
        """INSERT INTO news_input_versions(source_news_id,schema_version,input_hash,payload)
        VALUES(%s,%s,%s,%s)""",
        (news["id"], news["schema_version"], fingerprint(news), Jsonb(news)),
    )


@pytest.fixture
def reprint(prepared, monkeypatch):
    conn, card, review = prepared
    original = conn.execute(
        "SELECT payload FROM news_input_versions WHERE id=1"
    ).fetchone()["payload"]
    copy = {
        **original,
        "id": "copy_0123456789ab",
        "source_id": "copy",
        "url": "https://example.org/reprint",
    }
    for source in (original["source_id"], "copy"):
        conn.execute(
            "INSERT INTO ingest_sources(id,name,publisher,kind,url) VALUES(%s,%s,%s,'media',%s)",
            (source, source, source, "https://example.org/feed"),
        )
    cluster = conn.execute(
        "INSERT INTO event_clusters(title,first_published_at,last_published_at) VALUES('test',now(),now()) RETURNING id"
    ).fetchone()["id"]
    for news, duplicate in ((original, False), (copy, True)):
        conn.execute(
            """INSERT INTO news(id,source_id,url,title,body,published_at,simhash,cluster_id,is_duplicate,dedup_distance)
            VALUES(%s,%s,%s,%s,%s,%s,0,%s,%s,%s)""",
            (
                news["id"],
                news["source_id"],
                news["url"],
                news["title"],
                news["body"],
                news["published_at"],
                cluster,
                duplicate,
                0 if duplicate else None,
            ),
        )
    save_version(conn, copy)
    monkeypatch.setenv(
        "DATABASE_URL",
        make_conninfo(
            os.environ["TEST_DATABASE_URL"],
            options=conn.info.get_parameters()["options"],
        ),
    )
    profile = conn.execute(
        "SELECT payload FROM company_profile_versions WHERE id=1"
    ).fetchone()["payload"]
    body = {
        "request_id": "req_intake_regression",
        "user_id": "test_reviewer",
        "company_id": card["company_id"],
        "role": card["role"],
        "profile": profile,
        "news": {
            "link": copy["url"],
            "title": copy["title"],
            "text": copy["body"],
            "published_at": copy["published_at"],
            "author": copy.get("author", ""),
        },
    }
    return conn, original, copy, body, card, review


@pytest.mark.parametrize(
    "field", ["body", "title", "author", "published_at", "date_guessed"]
)
def test_divergent_original_does_not_replace_submitted_reprint(
    reprint, monkeypatch, field
):
    conn, original, _, body, _, _ = reprint
    changed = dict(original)
    if field == "body":
        changed[field] = original[field].replace("15%", "14%", 1)
    elif field == "published_at":
        changed[field] = (
            datetime.fromisoformat(original[field]) + timedelta(days=1)
        ).isoformat()
    elif field == "date_guessed":
        changed[field] = not original[field]
    else:
        changed[field] = "Changed " + original.get(field, "")
    save_version(conn, changed)

    def forbidden_submit(*args, **kwargs):
        pytest.fail(
            "Conflicting evidence must not be submitted as the requested publication"
        )

    monkeypatch.setattr(intake, "submit", forbidden_submit)
    jobs_before = conn.execute(
        "SELECT count(*) AS n FROM recommendation_jobs"
    ).fetchone()["n"]
    with TestClient(http_api.app) as client:
        response = client.post("/agent/insight", json=body)
    assert response.status_code == 200
    result = response.json()
    assert result["outcome"] == "insufficient_data" and result["insight"] is None
    assert "расхождение источников" in result["explanation"]
    assert (
        conn.execute("SELECT count(*) AS n FROM recommendation_jobs").fetchone()["n"]
        == jobs_before
    )


def test_missing_original_does_not_submit_suppressed_version(reprint, monkeypatch):
    conn, original, _, body, _, _ = reprint
    conn.execute(
        "DELETE FROM news_input_heads WHERE source_news_id=%s", (original["id"],)
    )

    def forbidden_submit(*args, **kwargs):
        pytest.fail("A suppressed reprint must not be queued without its original")

    monkeypatch.setattr(intake, "submit", forbidden_submit)
    result = http_api.analyze(http_api.AnalysisRequest.model_validate(body))
    assert result["outcome"] == "insufficient_data" and result["insight"] is None
    assert "оригинала недоступна" in result["explanation"]


def test_equivalent_reprint_reuses_original_with_explicit_provenance(
    reprint, monkeypatch
):
    conn, original, copy, body, card, review = reprint
    publish(conn, 1, card, review)
    quote = "Выдержка из обзора банка"
    source = {
        "id": "alfa:test_bank#p1",
        "type": "alfa",
        "title": "Обзор банка",
        "excerpt": quote,
    }
    conn.execute(
        "INSERT INTO research_documents(id,file,title,published,pages) "
        "VALUES('test_bank','test.pdf','Обзор банка','2026-09-11',1)"
    )
    conn.execute(
        "INSERT INTO research_chunks(document_id,page,chunk_no,content,extractor) "
        "VALUES('test_bank',1,0,%s,'excerpts.json')",
        (quote,),
    )
    conn.execute(
        "UPDATE insights SET card=jsonb_set(card,'{sources}',(card->'sources') || %s) WHERE id=%s",
        (Jsonb([source]), card["id"]),
    )
    selected = []

    def reuse(_conn, news, _profile, _role, *, priority=0):
        assert priority == 1  # admin checks go to the urgent lane
        selected.append(news)
        return 1

    monkeypatch.setattr(intake, "submit", reuse)
    result = http_api.analyze(http_api.AnalysisRequest.model_validate(body))
    assert selected == [original]
    assert result["outcome"] == "relevant"
    assert "использована версия оригинала" in result["explanation"]
    assert {original["url"], copy["url"]} <= {
        source.get("url") for source in result["insight"]["sources"]
    }
    returned_source = next(
        item for item in result["insight"]["sources"] if item["id"] == source["id"]
    )
    assert returned_source["bank_document"] == {
        "id": "test_bank",
        "date": "2026-09-11",
        "page": 1,
        "review_method": "matched_manual_transcription",
    }


def test_admin_submission_takes_the_urgent_lane(prepared):
    conn, card, _ = prepared
    news = conn.execute(
        "SELECT payload FROM news_input_versions WHERE id=1"
    ).fetchone()["payload"]
    profile = conn.execute(
        "SELECT payload FROM company_profile_versions WHERE id=1"
    ).fetchone()["payload"]
    waiting, running, fresh = [
        role
        for role in ("owner", "ceo", "cfo", "chief_accountant", "treasurer")
        if role != card["role"]
    ][:3]

    def lane(job_id):
        return conn.execute(
            "SELECT priority FROM recommendation_jobs WHERE id=%s", (job_id,)
        ).fetchone()["priority"]

    # A job still waiting in the regular queue moves to the urgent lane.
    queued = intake.submit(conn, news, profile, waiting)
    assert lane(queued) == 0
    assert intake.submit(conn, news, profile, waiting, priority=1) == queued
    assert lane(queued) == 1
    # One already running in the regular lane is left to finish there.
    busy = intake.submit(conn, news, profile, running)
    conn.execute(
        """UPDATE recommendation_jobs SET status='running',attempts=1,lease_token='t',
        lease_expires_at=now()+interval '1 minute' WHERE id=%s""",
        (busy,),
    )
    assert intake.submit(conn, news, profile, running, priority=1) == busy
    assert lane(busy) == 0
    # A new admin check is created in the urgent lane.
    assert lane(intake.submit(conn, news, profile, fresh, priority=1)) == 1
