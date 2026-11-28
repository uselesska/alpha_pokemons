"""Urgent lane for admin checks runs next to the regular queue, never behind it."""

import pytest

from ml.event_corpus_v1.locking import writer_lock
from ml.mvp_integration import lanes, runtime
from ml.mvp_integration.test_background import common_db  # noqa: F401 -- fixture


def test_lanes_have_separate_dispatch_guards(tmp_path, monkeypatch):
    monkeypatch.setattr(lanes, "DISPATCH", tmp_path)
    monkeypatch.setenv("ML_LANE", "main")
    main_guard = lanes.dispatch_guard()
    monkeypatch.setenv("ML_LANE", "priority")
    urgent_guard = lanes.dispatch_guard()
    assert main_guard != urgent_guard
    # A background call holds the main lane; an admin call still gets its lane at once,
    # while a second main-lane call has to wait.
    with writer_lock(main_guard):
        with writer_lock(urgent_guard):
            pass
        with (
            pytest.raises(ValueError, match="another_writer_is_active"),
            writer_lock(main_guard),
        ):
            pass
    monkeypatch.setenv("ML_LANE", "other")
    with pytest.raises(ValueError, match="invalid_ML_LANE"):
        lanes.dispatch_guard()


def test_runtime_starts_an_urgent_worker_unless_disabled(monkeypatch):
    monkeypatch.delenv("ML_PRIORITY_LANE", raising=False)
    envs = runtime.worker_envs({"X": "1"})
    assert set(envs) == {"main", "priority"}
    assert envs["main"]["WORKER_LANE"] == "main" and envs["main"]["ML_LANE"] == "main"
    assert envs["priority"]["WORKER_LANE"] == "priority"
    assert envs["priority"]["ML_LANE"] == "priority"
    assert all(env["X"] == "1" for env in envs.values())
    monkeypatch.setenv("ML_PRIORITY_LANE", "0")
    assert runtime.worker_envs({}) == {"all": {"WORKER_LANE": "all", "ML_LANE": "main"}}


def test_urgent_jobs_do_not_pause_the_background(common_db, monkeypatch):  # noqa: F811
    conn = common_db
    monkeypatch.delenv("ML_PRIORITY_LANE", raising=False)
    assert not lanes.main_queue_busy(conn)
    conn.execute(
        "INSERT INTO recommendation_jobs(status,company_id,pipeline_version,priority) "
        "VALUES('queued','U_1','fulltext-role-alfa/2',1)"
    )
    assert not lanes.main_queue_busy(conn)
    # One shared lane: the background yields to every job, as before.
    monkeypatch.setenv("ML_PRIORITY_LANE", "0")
    assert lanes.main_queue_busy(conn)
    monkeypatch.delenv("ML_PRIORITY_LANE")
    conn.execute(
        "INSERT INTO recommendation_jobs(status,company_id,pipeline_version) "
        "VALUES('running','U_1','fulltext-role-alfa/2')"
    )
    assert lanes.main_queue_busy(conn)
