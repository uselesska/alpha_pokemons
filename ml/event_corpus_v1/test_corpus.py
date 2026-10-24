import json
import re
import subprocess
import sys

import httpx
import pytest

from ml.business_analysis_v1.live_smoke import Live
from ml.business_analysis_v1.research_ledger import Ledger
from ml.event_corpus_v1.corpus import Corpus, batch, body_for, configuration, digest
from ml.event_corpus_v1.locking import writer_lock
from ml.news_events_v1.contracts import Extraction, NewsSnapshot
from ml.news_events_v1.pipeline import baseline


@pytest.fixture
def news():
    return NewsSnapshot(
        id="test_0123456789ab",
        source_id="test",
        url="https://example.org/a",
        title="Бюджет на 2027–2029 годы",
        published_at="2026-10-24T00:00:00Z",
    )


def raw(news):
    value = baseline(news).model_dump(include=set(Extraction.model_fields))
    value["facts"][0]["dates"] = ["2027–2029 годы"]
    return json.dumps(value)


def test_replay_cache_failures_and_version_invalidation(tmp_path, news, monkeypatch):
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **k: pytest.fail("offline"))
    corpus = Corpus("test", configuration(), tmp_path)
    recording = {digest(body_for(news, corpus.config)): {"response": raw(news)}}
    first = batch(corpus, [news], recordings=recording)
    assert first["statuses"] == {"extracted": 1}
    assert batch(corpus, [news])["cache_hits"] == 1
    assert corpus.get(news)["events"][0]["facts"][0]["dates"] == ["2027–2029 годы"]
    assert corpus.get(news.model_copy(update={"title": "Changed"})) is None
    for key in (
        "model",
        "prompt_version",
        "schema_fingerprint",
        "validator_version",
        "revision",
        "prompt_fingerprint",
    ):
        changed = {
            **corpus.config,
            key: "changed" if key != "prompt_version" else "extract/2",
        }
        assert Corpus(key, changed, tmp_path).get(news) is None
    failed = Corpus("failed", configuration(), tmp_path)
    failed.save(news, raw="bad JSON")
    assert batch(failed, [news])["cache_hits"] == 1
    assert failed.get(news)["status"] == "extraction_failed"
    with pytest.raises(ValueError, match="immutable"):
        failed.save(news, raw=raw(news))


def test_resume_keeps_completed_and_feature_change_does_not_pay(
    tmp_path, news, monkeypatch
):
    corpus = Corpus("resume", configuration(), tmp_path)
    corpus.save(news, raw=raw(news))
    other = news.model_copy(update={"id": "test_1123456789ab"})
    assert batch(corpus, [news, other])["statuses"] == {
        "extracted": 1,
        "needs_reprocessing": 1,
    }
    before = corpus.key(news)
    monkeypatch.setattr("ml.event_corpus_v1.corpus.FEATURES", "gazetteer/next")
    assert corpus.key(news) == before
    assert corpus.get(news)["feature_version"] == "gazetteer/next"
    assert (
        batch(
            corpus,
            [news, other],
            recordings={
                digest(body_for(other, corpus.config)): {"response": raw(other)}
            },
        )["cache_hits"]
        == 1
    )
    assert not (corpus.path / "writer.lock").exists()


@pytest.mark.parametrize("balance", [70, 69, None])
def test_budget_guard_never_dispatches(tmp_path, balance):
    def route(req):
        assert req.method == "GET"
        return httpx.Response(200, json={"info": {"spend": 0, "max_budget": balance}})

    live = Live(
        httpx.Client(transport=httpx.MockTransport(route)),
        "fake",
        Ledger(tmp_path / "ledger.sqlite3"),
        tmp_path,
    )
    with pytest.raises(ValueError):
        live.complete(
            {"response_format": {"json_schema": {"name": "news_event"}}},
            "test",
            prompt_version="extract/3",
        )
    assert live.ledger.balance()["used"] == 0


def test_unsupported_quotes_mentions_numbers_and_modality_are_not_rewritten(
    tmp_path, news
):
    corpus = Corpus("strict", configuration(), tmp_path)
    value = json.loads(raw(news))
    value["facts"][0]["entities"] = ["not in quote"]
    assert corpus.save(news, raw=json.dumps(value))["status"] == "extraction_failed"


def test_interrupted_dispatch_is_not_silently_retried(tmp_path, news):
    class Interrupted:
        stopped = False

        def complete(self, *a, **k):
            raise KeyboardInterrupt

        def last_attempt(self, *a):
            return None

    corpus = Corpus("interrupted", configuration(), tmp_path)
    with pytest.raises(KeyboardInterrupt):
        batch(corpus, [news], gateway=Interrupted())
    assert "unknown_spent" in corpus.get(news)["error"]
    assert batch(corpus, [news], gateway=Interrupted())["cache_hits"] == 1


def test_balance_failure_after_response_keeps_paid_output(tmp_path, news):
    class AfterResponse:
        stopped = True

        def complete(self, *a, **k):
            raise ValueError("gateway_balance_unavailable")

        def last_attempt(self, *a):
            return {
                "response": raw(news),
                "usage": {"prompt_tokens": 10},
                "attempt_id": 123,
            }

    corpus = Corpus("post-balance", configuration(), tmp_path)
    assert batch(corpus, [news], gateway=AfterResponse())["state"] == "stopped"
    record = corpus.get(news)
    assert record["status"] == "extracted" and record["usage"]["prompt_tokens"] == 10
    assert batch(corpus, [news])["cache_hits"] == 1


def test_year_range_fix_does_not_accept_reversed_or_impossible_dates(tmp_path, news):
    for i, date in enumerate(("2029–2027 годы", "31 февраля 2026")):
        source = news.model_copy(update={"title": date})
        value = json.loads(raw(news))
        value["summary"] = date
        value["facts"][0].update(quote=date, dates=[date])
        assert (
            Corpus(f"bad-date-{i}", configuration(), tmp_path).save(
                source, raw=json.dumps(value)
            )["status"]
            == "extraction_failed"
        )


def test_process_lock_releases_after_abrupt_exit(tmp_path):
    path = tmp_path / "writer.guard"
    code = "from pathlib import Path; import os,sys; from ml.event_corpus_v1.locking import writer_lock\nwith writer_lock(Path(sys.argv[1])): os._exit(7)"
    assert (
        subprocess.run([sys.executable, "-c", code, str(path)], check=False).returncode
        == 7
    )
    with (
        writer_lock(path),
        pytest.raises(ValueError, match="another_writer"),
        writer_lock(path),
    ):
        pytest.fail("second writer entered")
    with writer_lock(path):
        pass


def test_explicit_saved_response_recovery_keeps_modality_and_provenance(tmp_path, news):
    from ml.event_corpus_v1.corpus import recover_saved
    from ml.news_events_v1.pipeline import write_json

    corpus = Corpus("recover", configuration(), tmp_path)
    write_json(
        corpus.path / "reservations" / f"{corpus.key(news)}.json",
        {"status": "unknown_spent"},
    )
    recording = {digest(body_for(news, corpus.config)): {"response": raw(news)}}
    assert (
        recover_saved(corpus, [news], recording, "recover after interrupted disk write")
        == 1
    )
    record = corpus.get(news)
    assert record["events"][0]["assertion_status"] == "occurred"
    for span in record["provenance"]:
        assert (
            getattr(news, span["field"])[span["start"] : span["end"]] == span["quote"]
        )
    assert recover_saved(corpus, [news], recording, "same recovery") == 0


def test_truncated_raw_file_does_not_block_other_saved_responses(tmp_path, monkeypatch):
    from ml.event_corpus_v1.corpus import saved_responses

    monkeypatch.setattr("ml.event_corpus_v1.corpus.ROOT", tmp_path)
    (tmp_path / "attempt-broken.json").write_text('{"status":"unknown_spent"')
    body = {"model": "test"}
    (tmp_path / "attempt-good.json").write_text(
        json.dumps({"request": body, "response": "{}"})
    )
    saved = saved_responses(tmp_path)
    assert list(saved) == [digest(body)]


def test_correct_abstention_is_separate_from_meaningful_type_accuracy(tmp_path, news):
    from ml.event_corpus_v1.report import quality

    corpus = Corpus("abstain", configuration(), tmp_path)
    corpus.save(
        news,
        raw=json.dumps(
            {
                "status": "insufficient_data",
                "event_type": "unknown",
                "assertion_status": "uncertain",
                "summary": None,
                "facts": [],
                "information_gaps": ["No assertion"],
            }
        ),
    )
    report = quality(
        corpus,
        [
            {
                "news": news.model_dump(),
                "answerable": False,
                "event_types": ["unknown"],
                "assertion_statuses": ["uncertain"],
            }
        ],
    )
    group = report["groups"]["all"]
    assert group["correct_abstention"] == 1
    assert group["event_type_correct"] == group["modality_correct"] == 0
    assert group["answerable_sources"] == 0

    false_positive = Corpus("false-positive", configuration(), tmp_path)
    false_positive.save(news, raw=raw(news))
    event = false_positive.get(news)["events"][0]
    group = quality(
        false_positive,
        [
            {
                "news": news.model_dump(),
                "answerable": False,
                "event_types": [event["event_type"]],
                "assertion_statuses": [event["assertion_status"]],
            }
        ],
    )["groups"]["all"]
    assert group["false_positive_event"] == 1
    assert group["event_type_correct"] == group["modality_correct"] == 0


def test_reasoning_configuration_is_in_request_and_cache_key(tmp_path, news):
    ordinary = Corpus("ordinary", configuration(), tmp_path)
    low = Corpus("low", configuration(reasoning_effort="low"), tmp_path)
    assert ordinary.key(news) != low.key(news)
    assert "reasoning_effort" not in body_for(news, ordinary.config)
    assert body_for(news, low.config)["reasoning_effort"] == "low"
    larger = Corpus("larger", configuration(max_tokens=8000), tmp_path)
    assert "max_tokens" not in ordinary.config
    assert body_for(news, ordinary.config)["max_tokens"] == 2000
    assert body_for(news, larger.config)["max_tokens"] == 8000
    assert ordinary.key(news) != larger.key(news)
    four = configuration(max_tokens=4000)
    assert body_for(news, four)["max_tokens"] == 4000
    assert Corpus("four", four, tmp_path).key(news) != ordinary.key(news)


def test_collection_preserves_disjoint_settings_and_rejects_paid_use(tmp_path, news):
    from ml.event_corpus_v1.collection import compose

    old = Corpus("old", configuration(), tmp_path)
    new = Corpus("new", configuration(max_tokens=4000), tmp_path)
    other = news.model_copy(update={"id": "test_1123456789ab"})
    old.save(news, raw=raw(news))
    new.save(other, raw="bad JSON")
    result = compose("combined", [old, new], [news, other], tmp_path)
    assert result["statuses"] == {"extracted": 1, "extraction_failed": 1}
    combined = Corpus("combined", result["config"], tmp_path)
    assert combined.get(news)["config"] == old.config
    assert combined.get(other)["config"] == new.config
    assert combined.get(news.model_copy(update={"title": "Changed"})) is None
    with pytest.raises(ValueError, match="read-only"):
        body_for(news, combined.config)
    with pytest.raises(ValueError, match="read-only"):
        combined.save(news, raw=raw(news))
    new.save(news, raw="bad JSON")
    with pytest.raises(ValueError, match="overlap"):
        combined.get(news)
    with pytest.raises(ValueError, match="overlap"):
        compose("overlap", [old, new], [news], tmp_path)


def test_unlabeled_sources_are_not_claimed_as_semantic_gold(tmp_path, news):
    from ml.event_corpus_v1.report import quality

    corpus = Corpus("unlabeled", configuration(), tmp_path)
    corpus.save(news, raw=raw(news))
    group = quality(corpus, [{"news": news.model_dump()}])["groups"]["all"]
    assert group["count"] == group["extracted"] == 1
    assert group["semantic_labeled_sources"] == group["event_type_correct"] == 0


def test_portable_numeric_pattern_preserves_validation_and_old_cache(tmp_path, news):
    from ml.event_corpus_v1.corpus import request_schema

    original = request_schema()["$defs"]["Fact"]["properties"]["numbers"]["items"][
        "pattern"
    ]
    portable = request_schema(True)["$defs"]["Fact"]["properties"]["numbers"]["items"][
        "pattern"
    ]
    for value in ("12,1 млрд рублей", "-3%", "25", "три", "рубли", "\n12\n", "5"):
        assert bool(re.search(original, value)) == bool(re.fullmatch(portable, value))
    old = Corpus("original", configuration(), tmp_path)
    key = old.key(news)
    old.save(news, raw=raw(news))
    changed = Corpus("portable", configuration(portable_numbers=True), tmp_path)
    assert changed.key(news) != key
    assert old.get(news)["status"] == "extracted"
    assert (
        body_for(news, old.config)["response_format"]["json_schema"]["schema"]
        == request_schema()
    )
