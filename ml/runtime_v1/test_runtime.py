"""Offline persisted-news → candidate regression smoke."""

import json
from pathlib import Path

from ml.company_event_matching_v1.matching import load_profiles
from ml.news_events_v1.pipeline import read_snapshot
from ml.runtime_v1.store import Store
from ml.runtime_v1.worker import process_one, seed_demo

FIXTURES = Path("ml/integration_v1/fixtures/events.jsonl")
PROFILES = Path("ml/company_profiles_v1/results/company_profiles.jsonl")


def test_persisted_candidate_is_idempotent_and_not_published(tmp_path):
    url = "sqlite:///" + (tmp_path / "runtime.db").as_posix()
    store = Store(url)
    store.initialize()
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    event = json.loads(FIXTURES.read_text(encoding="utf-8").splitlines()[1])
    item = next(n for n in news if n.id == event["news_id"])
    seed_demo(store, item, 42)
    saved = tmp_path / "event.jsonl"
    saved.write_text(json.dumps(event), encoding="utf-8")
    profiles = load_profiles(PROFILES)
    outcome = process_one(store, saved, profiles)
    assert outcome["status"] == "done"
    rows = store.execute("SELECT * FROM insight_candidates").fetchall()
    assert rows
    card = json.loads(rows[0]["payload"])
    assert card["news_id"] == item.id
    assert card["event_id"] == "42"
    assert card["verification_status"] == "review_required"
    assert card["facts"] and card["sources"][0]["url"] == item.url
    assert store.execute("SELECT count(*) AS n FROM insights").fetchone()["n"] == 0
    assert process_one(store, saved, profiles)["status"] == "idle"
    store.execute("UPDATE enrichment_jobs SET status='queued', finished_at=NULL")
    assert process_one(store, saved, profiles)["status"] == "done"
    assert len(store.execute("SELECT * FROM insight_candidates").fetchall()) == len(
        rows
    )
    store.close()


def make_job(tmp_path):
    store = Store("sqlite:///" + (tmp_path / "runtime.db").as_posix())
    store.initialize()
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    event = json.loads(FIXTURES.read_text(encoding="utf-8").splitlines()[1])
    item = next(n for n in news if n.id == event["news_id"])
    seed_demo(store, item, 42)
    saved = tmp_path / "event.jsonl"
    saved.write_text(json.dumps(event), encoding="utf-8")
    return store, saved, event


def test_conflicting_annotation_fails_closed(tmp_path):
    from ml.news_events_v1.contracts import NewsEvent
    from ml.news_events_v1.pipeline import to_annotation

    store, saved, event = make_job(tmp_path)
    row = to_annotation(NewsEvent.model_validate(event))
    row["news_id"] = "wrong"
    saved.write_text(json.dumps(row), encoding="utf-8")
    result = process_one(store, saved, load_profiles(PROFILES))
    assert result["code"] == "invalid_input"
    assert (
        store.execute("SELECT count(*) AS n FROM insight_candidates").fetchone()["n"]
        == 0
    )
    assert (
        store.execute("SELECT count(*) AS n FROM news_annotations").fetchone()["n"] == 0
    )
    assert (
        store.execute("SELECT status,last_error FROM enrichment_jobs").fetchone()[
            "status"
        ]
        == "failed"
    )
    store.close()


def test_expired_lease_fences_old_worker_and_survives_reconnect(tmp_path):
    from ml.runtime_v1.worker import claim, fail

    store, _, _ = make_job(tmp_path)
    first = claim(store)
    second_store = Store("sqlite:///" + (tmp_path / "runtime.db").as_posix())
    assert claim(second_store) is None
    store.execute(
        "UPDATE enrichment_jobs SET lease_expires_at='2000-01-01T00:00:00+00:00'"
    )
    second = claim(second_store)
    assert second[1] == first[1] + 1
    assert not fail(store, first, "old_worker")
    assert fail(second_store, second, "temporary", transient=True)
    store.close()
    second_store.close()
    reconnected = Store("sqlite:///" + (tmp_path / "runtime.db").as_posix())
    row = reconnected.execute("SELECT * FROM enrichment_jobs").fetchone()
    assert row["status"] == "queued" and row["last_error"] == "temporary"
    reconnected.close()


def test_rollback_recovers_without_partial_annotation(tmp_path):
    store, saved, _ = make_job(tmp_path)
    store.execute("""CREATE TRIGGER candidate_failure BEFORE INSERT ON insight_candidates
        BEGIN SELECT RAISE(ABORT,'injected'); END""")
    import sqlite3

    import pytest

    with pytest.raises(sqlite3.IntegrityError):
        process_one(store, saved, load_profiles(PROFILES))
    assert (
        store.execute("SELECT count(*) AS n FROM news_annotations").fetchone()["n"] == 0
    )
    assert (
        store.execute("SELECT status FROM enrichment_jobs").fetchone()["status"]
        == "running"
    )
    store.execute("DROP TRIGGER candidate_failure")
    store.execute(
        "UPDATE enrichment_jobs SET lease_expires_at='2000-01-01T00:00:00+00:00'"
    )
    assert process_one(store, saved, load_profiles(PROFILES))["status"] == "done"
    store.close()


def test_insufficient_data_has_annotation_but_no_candidate(tmp_path):
    store, saved, event = make_job(tmp_path)
    event.update(
        status="insufficient_data",
        event_type="unknown",
        summary=None,
        facts=[],
        information_gaps=["Not enough supported facts"],
        tag_evidence=[],
    )
    saved.write_text(json.dumps(event), encoding="utf-8")
    assert process_one(store, saved, load_profiles(PROFILES))["candidates"] == 0
    assert (
        store.execute("SELECT count(*) AS n FROM news_annotations").fetchone()["n"] == 1
    )
    store.close()


def test_lead_matches_known_go_examples():
    from ml.runtime_v1.worker import lead

    assert lead("  A\n\tB  ") == "A B"
    assert lead("word " * 101) == ("word " * 100).rstrip() + "…"
    assert lead("a" * 300 + "." + "b" * 250) == "a" * 300 + "."
    assert lead("я" * 300 + "." + "б" * 250) == "я" * 300 + "."


def test_reprocessing_preserves_embedding_and_company_key(tmp_path):
    store, saved, _ = make_job(tmp_path)
    profiles = load_profiles(PROFILES)
    selected = next(p for p in profiles if p["company_id"] == "U_102920")
    assert process_one(store, saved, [selected])["candidates"] == 1
    key = store.execute("SELECT idempotency_key FROM insight_candidates").fetchone()[
        "idempotency_key"
    ]
    store.execute(
        "UPDATE news_annotations SET embedding='[0.1]',embedding_model='saved',severity=0.5"
    )
    store.execute("UPDATE enrichment_jobs SET status='queued',finished_at=NULL")
    process_one(store, saved, profiles)
    rows = store.execute(
        "SELECT * FROM insight_candidates WHERE company_id=?", (selected["company_id"],)
    ).fetchall()
    assert len(rows) == 1 and rows[0]["idempotency_key"] == key
    annotation = store.execute("SELECT * FROM news_annotations").fetchone()
    assert (
        annotation["embedding"] == "[0.1]" and annotation["embedding_model"] == "saved"
    )
    assert annotation["severity"] == 0.5
    store.close()


def test_crash_recovery_has_attempt_limit(tmp_path):
    from ml.runtime_v1.worker import claim

    store, _, _ = make_job(tmp_path)
    for attempt in range(1, 4):
        assert claim(store)[1] == attempt
        store.execute(
            "UPDATE enrichment_jobs SET lease_expires_at='2000-01-01T00:00:00+00:00'"
        )
    assert claim(store) is None
    job = store.execute("SELECT * FROM enrichment_jobs").fetchone()
    assert job["status"] == "failed" and job["last_error"] == "retry_limit"
    store.close()


def test_cli_does_not_hide_failed_job_with_idle(tmp_path, monkeypatch):
    from ml.runtime_v1.__main__ import main

    store, saved, _ = make_job(tmp_path)
    saved.write_text("{}", encoding="utf-8")
    store.close()
    monkeypatch.setenv(
        "DATABASE_URL", "sqlite:///" + (tmp_path / "runtime.db").as_posix()
    )
    monkeypatch.setenv("ML_EVENTS", str(saved))
    monkeypatch.setenv("ML_COMPANY_IDS", "U_102920")
    assert main(["--max-jobs", "2"]) == 1
