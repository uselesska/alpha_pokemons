import copy
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer

import httpx
import pytest

from ml.news_events_v1.contracts import Extraction
from ml.news_events_v1.pipeline import baseline

from .__main__ import make_handler
from .inspector import clean
from .pipeline import Pipeline, compose


@pytest.fixture(scope="module")
def shared(tmp_path_factory):
    return Pipeline(tmp_path_factory.mktemp("demo"))


@pytest.fixture
def pipe(shared, tmp_path):
    result = copy.copy(shared)
    result.storage = tmp_path
    result.analyses = copy.deepcopy(shared.analyses)
    result.run_lock = threading.Lock()
    result.live_lock = threading.Lock()
    return result


def local(pipe, ids=None, role="cfo"):
    trace = pipe.new(
        ids or pipe.curated["news_ids"], "U_1595", role, "local", "curated"
    )
    return pipe.execute(trace)


def test_portable_live_recording_viewable_but_weak_analysis_blocked(
    shared, monkeypatch
):
    monkeypatch.setattr(
        httpx.Client, "post", lambda *a, **k: pytest.fail("offline replay")
    )
    trace = shared.load("2fe81ae577df42d9b76f182180a5fca0")
    assert len(trace["events"]) == 5 and len(trace["pairs"]) == 575
    assert all(
        s["unit"] == "pairs" for s in trace["stages"] if s["id"] in ("ranking", "role")
    )
    assert (
        next(s for s in trace["stages"] if s["id"] == "events")["status"] == "replayed"
    )
    previous = trace["analysis"][0]
    with pytest.raises(
        ValueError, match="economic applicability required|stale recording"
    ):
        shared.analyze(trace, previous["pair_id"])
    assert trace["analysis"][0] == previous


def test_portable_recording_view_does_not_relax_dataset_reuse_guard(shared):
    trace = shared.load("2fe81ae577df42d9b76f182180a5fca0")
    historical_fingerprint = copy.deepcopy(trace["source_fingerprint"])
    trace["source_fingerprint"] = {
        **historical_fingerprint,
        "profiles": "different-dataset",
    }
    with pytest.raises(ValueError, match="stale recording"):
        shared.current(trace)
    assert shared.load(trace["run_id"])["source_fingerprint"] == historical_fingerprint


def test_real_local_route_counts_lineage_and_no_network(pipe, monkeypatch):
    def forbidden(*a, **kw):
        pytest.fail("Local/page load must not call inference")

    monkeypatch.setattr(httpx.Client, "post", forbidden)
    assert len(pipe.catalog()["profiles"]) == 115
    assert len(pipe.catalog()["news"]) == 727
    trace = local(pipe)
    assert len(trace["events"]) == 10 and len(trace["pairs"]) == 1150
    assert trace["feed"] and all(not c["published"] for c in trace["feed"])
    for card in trace["feed"]:
        assert card["news_id"] in trace["news_by_id"]
        assert set(card["lineage"]["event_ids"]) <= {e["id"] for e in trace["events"]}
        assert set(card["lineage"]["candidate_match_ids"]) <= {
            p["id"] for p in trace["pairs"]
        }
        assert all(
            f.startswith("profile:U_1595:") for f in card["lineage"]["feature_ids"]
        )
    for stage in trace["stages"]:
        assert stage["input_count"] == len(stage["inputs"])
        assert stage["output_count"] == len(stage["outputs"])
        assert stage["rejected_count"] == len(stage["rejected"])
    assert (
        next(s for s in trace["stages"] if s["id"] == "role")["status"] == "unavailable"
    )
    assert pipe.load(trace["run_id"]) == trace


def test_live_completion_waits_for_usage(pipe, monkeypatch, tmp_path):
    from contextlib import contextmanager
    from types import SimpleNamespace

    nid = pipe.curated["news_ids"][0]
    trace = pipe.new([nid], "U_1595", "cfo", "live")
    seen = []
    save = pipe.save

    def capture(trace):
        if trace["state"] == "complete":
            seen.append(len(trace["model_usage"]))
        save(trace)

    @contextmanager
    def fake_live(run_id):
        (tmp_path / "attempt-1.json").write_text('{"usage":{"total_tokens":12}}')
        yield SimpleNamespace(
            output=tmp_path,
            budgets=[],
            complete=lambda *a, **k: baseline(pipe.source.by_id[nid]).model_dump_json(
                include=set(Extraction.model_fields)
            ),
        )

    monkeypatch.setattr(pipe, "live", fake_live)
    monkeypatch.setattr(pipe, "save", capture)
    result = pipe.execute(trace)
    assert result["state"] == "complete" and seen and all(n == 1 for n in seen)


def test_completed_corpus_replay_has_final_diagnostics_and_no_network(
    pipe, monkeypatch, tmp_path
):
    from ml.event_corpus_v1.corpus import Corpus, configuration

    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda *a, **k: pytest.fail("corpus replay must be offline"),
    )
    news = pipe.source.by_id[pipe.curated["news_ids"][0]]
    corpus = Corpus("test-corpus", configuration(), tmp_path / "corpora")
    corpus.save(
        news,
        raw=baseline(news).model_dump_json(include=set(Extraction.model_fields)),
        telemetry={"usage": {"prompt_tokens": 12}},
    )
    corpus.view([news])
    monkeypatch.setattr("ml.event_corpus_v1.report.open_corpus", lambda name: corpus)
    save = pipe.save
    complete = []

    def capture(trace):
        if trace["state"] == "complete":
            assert "corpus_matching" in trace and trace["model_usage"]
            assert all(
                e["origin"] == "event corpus cache hit; no new inference"
                for e in trace["events"]
            )
            assert all("corpus_record" in e["diagnostics"] for e in trace["events"])
            complete.append(trace["run_id"])
        save(trace)

    monkeypatch.setattr(pipe, "save", capture)
    result = pipe.corpus_trace("test-corpus", "U_111822", "cfo")
    assert complete == [result["run_id"]]
    assert result["corpus_matching"]["companies"] == 115
    monkeypatch.setattr(pipe, "save", save)
    replay = pipe.new([news.id], "U_111822", "cfo", "replay")
    assert (
        next(s for s in replay["stages"] if s["id"] == "events")["status"]
        == "requires_live_inference"
    )


def test_corpus_positive_can_build_analysis_after_cache_metadata(
    pipe, monkeypatch, tmp_path
):
    from ml.event_corpus_v1.corpus import Corpus, configuration

    news = pipe.source.by_id["lenta_economics_73c300cef5a0"]
    # Constructed scope fixture; this does not amend the saved real news corpus.
    news = news.model_copy(update={"title": "Банк России снизил ключевую ставку"})
    monkeypatch.setitem(pipe.source.by_id, news.id, news)
    corpus = Corpus("rate", configuration(), tmp_path / "corpora")
    corpus.save(
        news, raw=baseline(news).model_dump_json(include=set(Extraction.model_fields))
    )
    corpus.view([news])
    monkeypatch.setattr("ml.event_corpus_v1.report.open_corpus", lambda name: corpus)
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **k: pytest.fail("offline"))
    result = pipe.corpus_trace("rate", "U_19717", "cfo")
    pair = next(p for p in result["pairs"] if p["company_id"] == "U_19717")
    assert pair["accepted"] and pair["candidate"]["processing"]["cache_hit"]
    analysis = pipe.analyze(result, pair["id"])["analysis"][-1]
    assert analysis["status"] == "requires_live_inference"


def test_news_count_selection_and_validation(pipe):
    for count in (1, 25, len(pipe.source.by_id)):
        for selection in ("curated", "seed"):
            data = {"selection": selection, "count": count, "seed": 42}
            ids = pipe.select(data)
            assert len(ids) == count and len(set(ids)) == count
            assert ids == pipe.select(data)
            assert (
                len(pipe.new(ids, "U_1595", "cfo", "local")["input_news_ids"]) == count
            )
    assert pipe.select({"count": 10}) == pipe.curated["news_ids"]
    assert pipe.select({"count": 1}) == pipe.curated["news_ids"][:1]
    manual = pipe.select({"selection": "seed", "count": 25})
    assert pipe.select({"selection": "manual", "news_ids": manual}) == manual
    assert len(local(pipe, manual)["input_news_ids"]) == 25
    for count in (0, -1, 728, 1.5, True, "25", None):
        with pytest.raises(ValueError, match="invalid news count"):
            pipe.select({"selection": "seed", "count": count})


def test_trace_reads_and_atomic_updates_can_run_together(pipe):
    trace = pipe.new(pipe.curated["news_ids"][:1], "U_1595", "cfo", "local")

    def update():
        for _ in range(100):
            pipe.save(trace)

    def read():
        for _ in range(100):
            assert pipe.load(trace["run_id"])["run_id"] == trace["run_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(update), pool.submit(read)]
        for future in futures:
            future.result()


def test_seed_reproducibility_and_input_validation(pipe):
    assert pipe.select({"selection": "seed", "seed": 42}) == pipe.select(
        {"selection": "seed", "seed": 42}
    )
    assert pipe.select({"selection": "seed", "seed": 43}) != pipe.select(
        {"selection": "seed", "seed": 42}
    )
    for ids in ([], ["unknown"], pipe.curated["news_ids"] * 2):
        with pytest.raises(ValueError):
            pipe.new(ids, "U_1595", "cfo", "local")
    with pytest.raises(ValueError):
        pipe.load("../../.env")


def test_zero_and_multiple_events_and_grouping(pipe):
    trace = pipe.new(pipe.curated["news_ids"][:2], "U_1595", "cfo", "local")
    first = trace["input_news_ids"][0]

    def provider(news):
        if news.id != first:
            return []
        event = baseline(news)
        # Cardinality test only: two source-supported extracts, not synthetic UI fixtures.
        return [event, event.model_copy(update={"summary": news.title[:20]})]

    result = pipe.execute(trace, event_provider=provider)
    assert len(result["events"]) == 2
    assert any(r["reason"] == "zero_events" for r in result["rejected_news"])
    assert len(result["feed"]) == 1 and len(result["feed"][0]["events"]) == 2
    assert len(result["pairs"]) == 230


def test_zero_matches_and_rejected_pairs_have_no_invented_reason(pipe):
    crypto = pipe.curated["news_ids"][4]
    trace = local(pipe, [crypto])
    assert len(trace["pairs"]) == 115 and not any(p["accepted"] for p in trace["pairs"])
    assert not trace["feed"]
    assert {p["reason"] for p in trace["pairs"]} == {
        "trade_country_is_not_goods_route_or_currency_exposure"
    }
    assert all(p["decision"]["level"] == "no_match" for p in trace["pairs"])


def test_exact_duplicate_filter_records_lineage(pipe):
    pipe.source = copy.copy(pipe.source)
    pipe.source.by_id = dict(pipe.source.by_id)
    a, b = pipe.curated["news_ids"][:2]
    pipe.source.by_id[b] = pipe.source.by_id[b].model_copy(
        update={"title": pipe.source.by_id[a].title}
    )
    trace = local(pipe, [a, b])
    duplicate = trace["rejected_news"][0]
    assert duplicate["reason"] == "exact_duplicate" and duplicate["duplicate_of"] == a
    assert len(trace["events"]) == 1


def test_ranking_roles_company_switch_and_replay_fingerprint(pipe):
    a = local(pipe)
    b = local(pipe, list(reversed(pipe.curated["news_ids"])))
    assert a["ranking"] == b["ranking"]
    replay = pipe.new(a["input_news_ids"], "U_1595", "cfo", "replay")
    assert replay["replay_of"] == a["run_id"] and replay["feed"] == a["feed"]
    changed = pipe.new(a["input_news_ids"], "U_1595", "ceo", "replay")
    assert changed["stages"][5]["status"] == "requires_live_inference"
    switched = pipe.recompose(a["run_id"], "U_10529", "ceo")
    assert all(
        c["company_id"] == "U_10529" and c["role"] == "ceo" for c in switched["feed"]
    )
    before = copy.deepcopy(a["ranking"])
    compose(a, "U_1595", "owner")
    assert before == a["ranking"]


@pytest.fixture
def legacy_analysis_pipe(pipe, monkeypatch):
    # Isolate historical Analyst replay orchestration; applicability has separate regressions.
    analyze = pipe.analyze

    def admitted_analysis(*args, **kwargs):
        with monkeypatch.context() as isolated:
            isolated.setitem(
                analyze.__func__.__globals__, "decide", lambda *a: {"accepted": True}
            )
            return analyze(*args, **kwargs)

    monkeypatch.setattr(pipe, "analyze", admitted_analysis)
    return pipe


def test_real_analysis_exact_replay_and_gate_blocks_critic(legacy_analysis_pipe):
    pipe = legacy_analysis_pipe
    trace = local(pipe)
    pair = next(
        p
        for p in trace["pairs"]
        if p["accepted"]
        and p["news_id"] == pipe.curated["news_ids"][0]
        and p["company_id"] == "U_1595"
    )
    trace = pipe.analyze(trace, pair["id"])
    record = trace["analysis"][-1]
    assert (
        record["status"] == "accept_for_review"
        and record["origin"] == "exact_saved_replay"
    )
    assert record["trace"]["critic"] is not None and not record["trace"]["published"]
    raw = json.loads(record["trace"]["analysis"]["response"])
    raw["mechanism"][0]["text"] += " Company profit grows 19%."
    calls = []

    def complete(body):
        calls.append(body)
        assert len(calls) == 1, "Gate must stop Critic dispatch"
        return json.dumps(raw)

    result = pipe.analyze(trace, pair["id"], live=True, complete=complete)
    rejected = result["analysis"][-1]
    assert rejected["status"] == "revise" and rejected["trace"]["critic"] is None
    assert result["feed"]


def test_mismatched_analysis_role_does_not_reuse_record(legacy_analysis_pipe):
    pipe = legacy_analysis_pipe
    trace = local(pipe, role="treasurer")
    pair = next(
        p
        for p in trace["pairs"]
        if p["accepted"]
        and p["news_id"] == pipe.curated["news_ids"][0]
        and p["company_id"] == "U_1595"
    )
    result = pipe.analyze(trace, pair["id"])
    assert result["analysis"][-1]["status"] == "requires_live_inference"


def test_stale_run_cannot_be_relabelled_as_current_replay(pipe):
    trace = local(pipe)
    pipe.dataset = {**pipe.dataset, "news": "changed"}
    with pytest.raises(ValueError, match="stale recording"):
        pipe.recompose(trace["run_id"], "U_1595", "ceo")
    pair = next(p for p in trace["pairs"] if p["accepted"])
    with pytest.raises(ValueError, match="stale recording"):
        pipe.analyze(trace, pair["id"])
    replay = pipe.new(trace["input_news_ids"], "U_1595", "cfo", "replay")
    assert not replay.get("replay_of")


def test_failed_new_analysis_resets_old_green_downstream(legacy_analysis_pipe):
    pipe = legacy_analysis_pipe
    trace = local(pipe)
    pair = next(
        p
        for p in trace["pairs"]
        if p["accepted"]
        and p["news_id"] == pipe.curated["news_ids"][0]
        and p["company_id"] == "U_1595"
    )
    trace = pipe.analyze(trace, pair["id"])
    assert next(s for s in trace["stages"] if s["id"] == "critic")["output_count"] == 1
    trace["selected_role"] = "treasurer"
    trace = pipe.analyze(trace, pair["id"])
    for name in ("gate", "critic"):
        row = next(s for s in trace["stages"] if s["id"] == name)
        assert row["status"] == "pending" and row["output_count"] == 0


def test_edge_counts_use_transferred_ids_not_all_matcher_outputs(legacy_analysis_pipe):
    pipe = legacy_analysis_pipe
    trace = local(pipe)
    pairs = [p for p in trace["pairs"] if p["accepted"] and p["company_id"] == "U_1595"]
    edge = next(
        e for e in trace["edges"] if e["from"] == "matching" and e["to"] == "ranking"
    )
    assert edge["count"] == len(pairs) < sum(p["accepted"] for p in trace["pairs"])
    trace = pipe.analyze(trace, pairs[0]["id"])
    assert (
        next(
            e
            for e in trace["edges"]
            if e["from"] == "matching" and e["to"] == "context"
        )["count"]
        == 1
    )


@pytest.mark.parametrize(
    "mode,posts",
    [
        ("low", 0),
        ("unavailable", 0),
        ("missing_reset", 0),
        ("post_low", 1),
        ("reset", 1),
        ("normal", 6),
    ],
)
def test_live_budget_and_no_request_count_limit(
    pipe, tmp_path, monkeypatch, mode, posts
):
    from . import pipeline as module

    ledger_root = tmp_path / "ml/.scratch/ml-quality-research"
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "api_key", lambda: "test-key")
    gets, sent = [0], []

    def handler(req):
        if req.method == "GET":
            gets[0] += 1
            if mode == "unavailable":
                return httpx.Response(503)
            return httpx.Response(
                200,
                json={
                    "info": {
                        "spend": 430
                        if mode == "low" or mode == "post_low" and gets[0] >= 3
                        else 0,
                        "max_budget": 500,
                        "budget_reset_at": None
                        if mode == "missing_reset"
                        else "changed"
                        if mode == "reset" and gets[0] >= 3
                        else "fixed",
                    }
                },
            )
        sent.append(req)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "{}"}}],
                "usage": {"total_tokens": 1},
            },
        )

    monkeypatch.setattr(
        module,
        "smoke_client",
        lambda: httpx.Client(transport=httpx.MockTransport(handler)),
    )
    body = {
        "model": "test",
        "response_format": {"json_schema": {"name": "news_event"}},
        "messages": [
            {},
            {
                "content": json.dumps(
                    {"context": {"schema_version": "evidence-context/2"}}
                )
            },
        ],
    }
    try:
        with pipe.live("test") as live:
            for i in range(6):
                live.complete(body, str(i), prompt_version="extract/2")
    except ValueError:
        assert mode != "normal"
    assert len(sent) == posts
    assert not (ledger_root / "visual-pipeline.lock").exists()


def test_live_extraction_keeps_invalid_raw_and_zero_events(pipe):
    trace = pipe.new(pipe.curated["news_ids"][:2], "U_1595", "cfo", "live")

    def complete(body, nid):
        assert (
            body["response_format"]["json_schema"]["schema"]
            == Extraction.model_json_schema()
        )
        return "broken"

    result = pipe.execute(trace, complete=complete)
    assert not result["events"] and not result["feed"]
    assert all(
        r["diagnostics"]["raw_response"] == "broken" for r in result["rejected_news"]
    )


def test_http_origin_input_limits_no_default_live_and_redaction(pipe, monkeypatch):
    monkeypatch.setenv("NEWS_EVENTS_API_KEY", "test-sensitive-value")
    assert clean(
        {"headers": {"Authorization": "secret"}, "text": "test-sensitive-value"}
    ) == {"text": "[REDACTED]"}
    with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(pipe)) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        address = f"http://127.0.0.1:{server.server_port}"
        with httpx.Client() as client:
            assert client.get(address + "/").status_code == 200
            assert client.get(address + "/api/catalog").status_code == 200
            assert client.get(address + "/.env").status_code == 404
            assert (
                client.get(
                    address + "/api/catalog", headers={"Host": "evil.example"}
                ).status_code
                == 403
            )
            assert client.post(address + "/api/run", json={}).status_code == 403
            assert (
                client.post(
                    address + "/api/run",
                    headers={"Origin": address},
                    json={"mode": "live"},
                ).status_code
                == 400
            )
            assert (
                client.post(
                    address + "/api/run",
                    headers={"Origin": address},
                    json={"x": "a" * 131073},
                ).status_code
                == 400
            )
        server.shutdown()
        thread.join()
