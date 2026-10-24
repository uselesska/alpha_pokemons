import pytest

from ml.news_events_v1.eval.experiment import AttemptBudget


def test_experiment_budget_survives_restart_and_blocks_31(tmp_path):
    path = tmp_path / "budget.json"
    for _ in range(30):
        AttemptBudget(path).reserve()
    with pytest.raises(ValueError, match="budget_exhausted"):
        AttemptBudget(path).reserve()
    assert AttemptBudget(path).used() == 30


def test_corrupt_budget_fails_closed(tmp_path):
    path = tmp_path / "budget.json"
    path.write_text('{"attempts":-1}')
    with pytest.raises(ValueError, match="invalid_budget"):
        AttemptBudget(path).reserve()


def test_non_json_quota_stops_restarted_runner_before_dispatch(tmp_path, monkeypatch):
    import httpx

    from ml.news_events_v1.eval import experiment

    real_client = httpx.Client
    calls = []

    def reply(request):
        calls.append(request)
        return httpx.Response(429, text="quota")

    monkeypatch.setattr(experiment, "ROOT", tmp_path)
    monkeypatch.setattr(experiment, "load_key", lambda: "fake-key")
    monkeypatch.setattr(
        experiment.httpx,
        "Client",
        lambda **kw: real_client(transport=httpx.MockTransport(reply), **kw),
    )
    prompt = __import__("pathlib").Path("ml/news_events_v1/prompts/extract-v2.txt")
    with pytest.raises(ValueError, match="stop_and_diagnose"):
        experiment.run("before", prompt)
    assert (tmp_path / "STOP").exists()
    assert AttemptBudget(tmp_path / "attempts.json").used() == 1
    with pytest.raises(ValueError, match="stopped"):
        experiment.run("before", prompt)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "content", ["[]", "null", "1", '{"event_type": []}', '{"event_type": {}}']
)
def test_non_object_json_counts_as_rejection(tmp_path, monkeypatch, content):
    from ml.news_events_v1.eval import phase_report
    from ml.news_events_v1.pipeline import write_json

    monkeypatch.setattr(phase_report, "ROOT", tmp_path)
    write_json(
        tmp_path / "before-0.json",
        {
            "status": "REJECTED",
            "error": "invalid_response",
            "responses": [{"content": content}],
        },
    )
    report = phase_report.score("before")
    assert report["items"] == 1
    assert report["validated"]["numerator"] == 0
    assert report["json_validity"]["numerator"] == 1
