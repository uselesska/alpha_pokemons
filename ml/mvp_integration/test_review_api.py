"""Only the new privileged publication boundary, using temporary synthetic data."""

import hashlib
import os

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from pydantic import TypeAdapter
from radar_ai.schemas.insight import FeatureRef

from ml.mvp_integration.feed_flow import ensure
from ml.mvp_integration.http_api import app
from ml.mvp_integration.presentation import feature_ref
from ml.mvp_integration.test_publisher import prepared  # noqa: F401


@pytest.fixture
def review_client(prepared, monkeypatch):  # noqa: F811 -- imported pytest fixture
    conn, card, _ = prepared
    token = "test-only-admin-session"
    ordinary = "test-only-company-session"
    conn.execute(
        "INSERT INTO users(id,login,password_hash,access_role,company_id,business_role) VALUES('test_viewer','test_viewer','no-login','company_user',%s,%s)",
        (card["company_id"], card["role"]),
    )
    for raw, user_id in [(token, "test_reviewer"), (ordinary, "test_viewer")]:
        conn.execute(
            "INSERT INTO auth_sessions(token_hash,user_id,expires_at) VALUES(%s,%s,now()+interval '1 hour')",
            (hashlib.sha256(raw.encode()).hexdigest(), user_id),
        )
    password = conninfo_to_dict(os.environ["TEST_DATABASE_URL"])["password"]
    monkeypatch.setenv("DATABASE_URL", make_conninfo(conn.info.dsn, password=password))
    with TestClient(app) as client:
        yield (
            client,
            conn,
            {"Authorization": "Bearer " + token},
            {"Authorization": "Bearer " + ordinary},
        )


def test_review_is_admin_only_and_preview_does_not_publish(review_client):
    client, conn, admin, ordinary = review_client
    assert client.get("/review/candidates").status_code == 401
    assert client.get("/review/candidates", headers=ordinary).status_code == 403
    assert client.get("/review/candidates/1", headers=admin).status_code == 200
    assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0


def test_derived_feature_ref_matches_card_schema():
    adapter = TypeAdapter(FeatureRef)
    assert (
        adapter.validate_python(feature_ref("derived.scale"))
        == "profile_field:derived.scale"
    )
    assert feature_ref("MAINOKVED_CODE") == "MAINOKVED_CODE"


def test_event_scope_and_manual_history(review_client, monkeypatch):
    client, conn, admin, ordinary = review_client
    monkeypatch.delenv("ML_EVENT_SCOPE_DATABASE_URL", raising=False)
    scope_path = "/review/event-scope-cards"
    assert client.get(scope_path, headers=ordinary).status_code == 403
    assert client.get(scope_path, headers=admin).json() == {"items": []}
    conn.execute(
        "CREATE TABLE run_artifacts (artifact_key text, arm text, stage text, payload jsonb)"
    )
    conn.execute("""INSERT INTO run_artifacts VALUES
        ('scope', 'v4', 'role', '{"status":"card","card":{"headline":"Новость"}}'),
        ('other', 'v3', 'role', '{"status":"card","card":{"headline":"Другая новость"}}')""")
    assert client.get(scope_path, headers=admin).json() == {
        "items": [{"id": "scope", "card": {"headline": "Новость"}}]
    }
    conn.execute("""INSERT INTO admin_analyses (id,requested_by,company_id,business_role,input,profile)
        VALUES ('an_manual','test_reviewer','U_1','cfo','{"title":"Ручная проверка"}','{}')""")
    assert client.get("/review/jobs", headers=ordinary).status_code == 403
    items = client.get("/review/jobs", headers=admin).json()["items"]
    manual = next(row for row in items if row["id"] == "an_manual")
    assert (manual["kind"], manual["title"], manual["status"]) == (
        "analysis",
        "Ручная проверка",
        "queued",
    )


def test_budget_is_admin_only_and_auth_precedes_gateway_access(
    review_client, monkeypatch
):
    from ml.mvp_integration import review_api

    client, _, admin, ordinary = review_client
    calls = []

    def balance():
        calls.append(True)
        return {"state": "ready", "remaining_rub": 452.65}

    monkeypatch.setattr(review_api, "gateway_budget", balance)
    assert client.get("/review/budget").status_code == 401
    assert client.get("/review/budget", headers=ordinary).status_code == 403
    assert calls == []
    response = client.get("/review/budget", headers=admin)
    assert response.status_code == 200 and response.json()["remaining_rub"] == 452.65
    assert response.headers["Cache-Control"] == "no-store"
    assert calls == [True]


def test_paid_budget_refresh_requires_admin(review_client, monkeypatch):
    from ml.mvp_integration import review_api

    client, _, admin, ordinary = review_client
    calls = []

    def refresh():
        calls.append(True)
        if len(calls) > 1:
            raise review_api.BudgetRefreshBusy
        return {"state": "ready", "remaining_rub": 298.02}

    monkeypatch.setattr(review_api, "refresh_gateway_budget", refresh)
    path = "/review/budget/refresh"
    assert client.get(path, headers=admin).status_code == 405
    assert client.post(path).status_code == 401
    assert client.post(path, headers=ordinary).status_code == 403
    assert calls == []
    response = client.post(path, headers=admin)
    assert response.status_code == 200
    assert response.json()["remaining_rub"] == 298.02
    assert response.headers["Cache-Control"] == "no-store"
    assert client.post(path, headers=admin).status_code == 429


def test_preparation_status_is_available_without_llm(review_client, monkeypatch):
    client, conn, _, ordinary = review_client
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    initial = client.get("/review/status", headers=ordinary)
    assert initial.status_code == 200
    assert initial.json()["processing"] == 1
    assert initial.json()["llm_configured"] is False
    assert (
        conn.execute("SELECT to_regclass('ml_feed_contexts') AS name").fetchone()[
            "name"
        ]
        is None
    )

    ensure(conn)
    conn.execute(
        """INSERT INTO ml_feed_contexts(company_id,role,user_id,job_ids)
        SELECT company_id,role,'test_viewer',ARRAY[id] FROM recommendation_jobs"""
    )
    conn.execute(
        "UPDATE recommendation_jobs SET status='failed', finished_at=now(), last_error='gateway_timeout'"
    )
    failed = client.get("/review/status", headers=ordinary)
    assert failed.status_code == 200
    assert failed.json()["processing"] == 0
    assert failed.json()["last_failed"] == 1


def test_review_click_binds_content_and_is_idempotent(review_client):
    client, conn, admin, _ = review_client
    preview = client.get("/review/candidates/1", headers=admin).json()
    body = {
        "candidate_hash": preview["candidate_hash"],
        "card_hash": preview["card_hash"],
        "confirm": False,
    }
    assert (
        client.post(
            "/review/candidates/1/approve", headers=admin, json=body
        ).status_code
        == 409
    )
    body.update(confirm=True, card_hash="0" * 64)
    assert (
        client.post(
            "/review/candidates/1/approve", headers=admin, json=body
        ).status_code
        == 409
    )
    body["card_hash"] = preview["card_hash"]
    assert (
        client.post(
            "/review/candidates/1/approve", headers=admin, json=body
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/review/candidates/1/approve", headers=admin, json=body
        ).status_code
        == 200
    )
    assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 1


def test_rejected_card_cannot_be_published(review_client):
    client, conn, admin, _ = review_client
    preview = client.get("/review/candidates/1", headers=admin).json()
    assert client.post("/review/candidates/1/reject", headers=admin).status_code == 200
    body = {
        "candidate_hash": preview["candidate_hash"],
        "card_hash": preview["card_hash"],
        "confirm": True,
    }
    assert (
        client.post(
            "/review/candidates/1/approve", headers=admin, json=body
        ).status_code
        == 409
    )
    assert conn.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0
