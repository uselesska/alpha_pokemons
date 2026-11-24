"""Critical safety/correctness checks only; no paid calls."""

import json
import os
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest

from .contracts import News, digest
from .gateway import Gateway
from .pipeline import pipeline_id, run_pipeline
from .store import Blocked, Store


def news(**overrides):
    return News.model_validate(
        {
            "schema_version": "news-fulltext/1",
            "id": "test_000000000001",
            "source_id": "test",
            "url": "https://example.org/1",
            "title": "ЦБ повысил ключевую ставку",
            "body": "Банк России повысил ключевую ставку до 10%. "
            + "Подробности опубликованы в сообщении. " * 8,
            "published_at": "2026-11-24T00:00:00+03:00",
            "date_guessed": False,
            "categories": [],
            "text_origin": "article",
            **overrides,
        }
    )


def event(source, quote=None):
    quote = quote or source.body.split(". ")[0] + "."
    start = source.body.index(quote)
    return {
        "category": "monetary_policy",
        "subject": "Банк России",
        "modality": "occurred",
        "event_date_text": None,
        "facts": [
            {"field": "body", "start": start, "end": start + len(quote), "quote": quote}
        ],
        "uncertainty": [],
    }


def output(*events):
    return {"status": "ok", "events": list(events), "information_gaps": []}


def test_multi_event_and_conservative_dedup():
    source = news(
        body="Банк России повысил ключевую ставку до 10%. Банк России опубликовал прогноз инфляции. "
        * 4
    )
    first = event(source)
    second = event(source, "Банк России опубликовал прогноз инфляции.")
    second["modality"] = "forecast"
    result = run_pipeline(
        source, 1, lambda _: output(first, second, first), "light", "extract"
    )
    assert result["status"] == "completed" and len(result["events"]) == 2
    duplicate = run_pipeline(
        news(
            **source.model_dump(),
        )
        if False
        else source,
        2,
        lambda _: output(first),
        "light",
        "extract",
    )
    assert result["events"][0]["key"] == duplicate["events"][0]["key"]
    changed = news(body=source.body, published_at="2026-11-25T00:00:00+03:00")
    other = run_pipeline(changed, 3, lambda _: output(first), "light", "extract")
    assert other["events"][0]["key"] != result["events"][0]["key"]


@pytest.mark.parametrize(
    "decision,expected",
    [("PASS", "completed"), ("UNCERTAIN", "completed"), ("SKIP", "skipped")],
)
def test_light_rescues_indirect_news_and_preserves_skip(decision, expected):
    source = news(
        title="Сообщение", body="Банк России сообщил о засухе в регионе. " * 8
    )
    calls = []

    def infer(spec):
        calls.append(spec["stage"])
        if spec["stage"] == "light":
            return {
                "decision": decision,
                "reason": "Weather affects harvest",
                "evidence": event(source)["facts"],
            }
        return output(event(source))

    result = run_pipeline(source, 1, infer, "light", "extract")
    assert result["status"] == expected
    assert calls == (["light"] if decision == "SKIP" else ["light", "extract"])


def test_bad_quote_is_not_confirmed_but_valid_neighbor_survives():
    source = news()
    bad = event(source)
    bad["facts"][0]["quote"] = "Придуманная цитата"
    result = run_pipeline(source, 1, lambda _: output(bad, event(source)), "l", "e")
    assert (
        len(result["events"]) == 1
        and len(result["rejected"]) == 1
        and result["partial"]
    )


def test_no_company_dependencies():
    # Check the worker import tree in a fresh process, without any profiles directory.
    import subprocess
    import sys

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import ml.night_event_corpus.worker; "
                "assert not any(x.startswith('ml.company') or x.startswith('ml.business') for x in sys.modules)"
            ),
        ],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "company_id" not in json.dumps(News.model_json_schema())


@pytest.fixture
def store():
    dsn = os.environ.get("NIGHT_TEST_DSN")
    if not dsn:
        pytest.skip("isolated PostgreSQL not configured")
    value = Store(dsn)
    value.db.execute("DROP SCHEMA IF EXISTS night_event_corpus CASCADE")
    value.db.execute("""CREATE TABLE IF NOT EXISTS public.news_input_versions(
        id bigserial PRIMARY KEY, input_hash text NOT NULL, payload jsonb NOT NULL,
        created_at timestamptz NOT NULL DEFAULT now())""")
    value.db.execute("TRUNCATE public.news_input_versions RESTART IDENTITY")
    value.migrate()
    yield value
    value.close()


def add(store, source=None):
    from psycopg.types.json import Jsonb

    source = source or news()
    return store.db.execute(
        "INSERT INTO public.news_input_versions(input_hash,payload) VALUES(%s,%s) RETURNING id",
        (digest(source.model_dump()), Jsonb(source.model_dump())),
    ).fetchone()["id"]


def test_atomic_persistence_duplicate_delivery_and_late_source(store):
    first = add(store)
    pipeline = pipeline_id("l", "e")
    assert store.enqueue(pipeline) == 1
    job = store.claim(pipeline)
    result = run_pipeline(news(), first, lambda _: output(event(news())), "l", "e")
    store.finish(job, result)
    assert store.enqueue(pipeline) == 0 and store.claim(pipeline) is None
    second = add(store, news(id="test_000000000002", url="https://example.org/2"))
    assert store.enqueue(pipeline) == 1
    job = store.claim(pipeline)
    assert job["news_version_id"] == second
    store.finish(job, result)
    assert store.report()["unique_events"] == 1 and store.report()["source_links"] == 2
    with pytest.raises(Blocked):
        store.finish(job, result)  # stale fence cannot commit again


def test_exact_cache_budget_unknown_and_recovery(store):
    from .pipeline import request_spec

    add(store)
    pipeline = pipeline_id("l", "e")
    store.enqueue(pipeline)
    job = store.claim(pipeline)
    spec = request_spec("extract", "e", news(), (0, len(news().body)))
    future = datetime.now(UTC) + timedelta(minutes=5)
    key, cached = store.reserve(job, spec, 1, Decimal(1), Decimal(600), future)
    assert cached is None
    store.response(key, {"saved": True}, {})
    assert store.reserve(job, spec, 1, Decimal(1), Decimal(600), future)[1] == {
        "saved": True
    }
    with pytest.raises(Blocked, match="request_limit"):
        store.reserve(job, {**spec, "model": "other"}, 1, None, Decimal(600), future)
    with pytest.raises(Blocked, match="deadline"):
        store.reserve(
            job, spec, 5, None, Decimal(600), datetime.now(UTC) - timedelta(seconds=1)
        )
    _key2, _ = store.reserve(
        job, {**spec, "model": "second"}, 5, None, Decimal(600), future
    )
    store.db.execute(
        "UPDATE night_event_corpus.jobs SET lease_until=now()-interval '1 second' WHERE id=%s",
        (job["id"],),
    )
    assert store.claim(pipeline) is None
    assert store.report()["statuses"]["needs_review"] == 1
    assert store.report()["unknown_spent"] == 1


def test_no_network_without_budget_and_cache_replay(store):
    from .pipeline import request_spec

    add(store)
    p = pipeline_id("l", "e")
    store.enqueue(p)
    job = store.claim(p)
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"content": json.dumps(output(event(news())))},
                    }
                ],
                "usage": {},
            },
        )

    gateway = Gateway(
        store,
        job,
        base_url="https://example.org/v1",
        key="offline-fake-key",
        deadline=datetime.now(UTC) + timedelta(minutes=2),
        transport=httpx.MockTransport(handler),
    )
    spec = request_spec("extract", "z-ai/glm-5.3-flash", news(), (0, len(news().body)))
    with pytest.raises(Blocked, match="unverified_pricing"):
        gateway(spec)
    assert not calls
    gateway.allow_unpriced = True
    assert gateway(spec) == gateway(spec)
    assert len(calls) == 1
    assert json.loads(calls[0].content)["reasoning_effort"] == "high"
    gateway.close()


def test_production_database_is_rejected():
    dsn = os.environ.get("NIGHT_TEST_DSN")
    if not dsn:
        pytest.skip("isolated PostgreSQL not configured")
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    params = conninfo_to_dict(dsn)
    params["dbname"] = "postgres"
    with pytest.raises(ValueError, match="refusing_non_dev"):
        Store(make_conninfo(**params))


def test_invalid_event_schema_does_not_discard_valid_neighbor():
    source = news()
    result = run_pipeline(
        source, 1, lambda _: output({"unexpected": True}, event(source)), "l", "e"
    )
    assert len(result["events"]) == 1
    assert result["rejected"][0]["code"] == "invalid_event_schema"


def test_worker_stops_at_wall_clock_deadline(store, tmp_path):
    import subprocess
    import sys

    key = tmp_path / "key"
    key.write_text("offline-fake-key")
    env = {
        **os.environ,
        "NIGHT_DATABASE_URL": os.environ["NIGHT_TEST_DSN"],
        "NIGHT_ENABLED": "1",
        "NIGHT_STOP_AT": (datetime.now(UTC) + timedelta(seconds=1)).isoformat(),
        "NIGHT_LLM_API_KEY_FILE": str(key),
        "NIGHT_LLM_BASE_URL": "https://example.org/v1",
    }
    result = subprocess.run(
        [sys.executable, "-m", "ml.night_event_corpus.worker", "continuous"],
        env=env,
        capture_output=True,
        timeout=6,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert b'"event": "stopped"' in result.stdout
    assert store.report()["llm_requests"] == 0


def test_offsets_are_recomputed_only_for_unique_exact_quotes():
    source = news()
    item = event(source)
    item["facts"][0]["end"] = 1
    result = run_pipeline(source, 1, lambda _: output(item), "l", "e")
    assert result["status"] == "completed"
    assert len(result["offset_corrections"]) == 1
    quote = event(source)["facts"][0]["quote"]
    ambiguous = news(body=(quote + " ") * 8)
    result = run_pipeline(ambiguous, 2, lambda _: output(item), "l", "e")
    assert result["status"] == "insufficient" and result["rejected"]
