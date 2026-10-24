"""Offline provenance, replay and monetary guard regression checks."""

import copy
import json
from pathlib import Path

import httpx
import pytest

from ml.company_event_matching_v1.matching import load_profiles
from ml.event_corpus_v1.locking import writer_lock
from ml.news_events_v1.contracts import NewsEvent
from ml.news_events_v1.pipeline import read_snapshot

from .runner import ControlledRunner
from .semantic import MODEL, Decision, build_context, request, review, validate_result


def test_published_schema_matches_request():
    saved = json.loads(
        Path(__file__)
        .with_name("semantic-decision-v1.schema.json")
        .read_text(encoding="utf-8")
    )
    assert saved == Decision.model_json_schema()


@pytest.fixture(scope="module")
def pair():
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    events = json.loads(
        Path("ml/company_event_matching_v1/ml042/fixtures.json").read_text(
            encoding="utf-8"
        )
    )["events"]
    event = NewsEvent.model_validate(events[0])
    source = next(n for n in news if n.id == event.news_id)
    profile = next(p for p in profiles if p["company_id"] == "U_19717")
    discovery = {
        "version": "discovery/1",
        "company_id": profile["company_id"],
        "news_id": source.id,
        "event_id": event.news_id,
        "reasons": ["test"],
    }
    return profile, event, source, discovery


def answer(context, decision="supported_conditional"):
    return {
        "schema_version": "semantic-decision/1",
        "pair_id": context["pair_id"],
        "event_id": context["event_id"],
        "company_id": context["company_id"],
        "event_modality": context["event_modality"],
        "decision": decision,
        "event_evidence_refs": [context["event_facts"][0]["id"]],
        "company_feature_refs": [context["company_features"][0]["id"]],
        "economic_bridge": "Test-only possible financing channel.",
        "realization_conditions": [
            "Actual applicable financing and repricing required."
        ],
        "missing_evidence": [],
        "unsupported_premises": [],
        "short_rationale": "Test only.",
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
    }


def test_context_preserves_scope_and_omits_person_data(pair):
    context = build_context(*pair)
    assert context["event_modality"] == pair[1].assertion_status
    assert context["source"]["url"] == pair[2].url
    assert "person_links" not in json.dumps(context)
    assert {f["field"] for f in context["source_excerpts"]} >= {"title"}
    for feature in context["company_features"]:
        assert feature["id"].startswith("profile:U_19717:raw.")
        assert feature["source"]["column"] == feature["path"].split(".")[-1]


@pytest.mark.parametrize("mutation", ["company", "news", "profile_source", "discovery"])
def test_source_and_profile_identity_fail_closed(pair, mutation):
    profile, event, news, discovery = copy.deepcopy(pair)
    if mutation == "company":
        profile["raw"]["SYNTHETIC_U"] = "U_1"
    elif mutation == "news":
        event.url = "https://wrong.example"
    elif mutation == "profile_source":
        profile["provenance"]["raw"]["REGION"]["column"] = "CITY"
    else:
        discovery["company_id"] = "U_1"
    with pytest.raises(ValueError):
        build_context(profile, event, news, discovery)


@pytest.mark.parametrize(
    "field,value",
    [
        ("company_id", "U_1"),
        ("event_evidence_refs", ["news:fake:fact:0"]),
        ("company_feature_refs", ["profile:U_1:raw.REGION"]),
        ("unsupported_premises", ["Company uses SMEV without evidence"]),
        ("event_modality", "opinion"),
        ("realization_conditions", []),
    ],
)
def test_unsupported_premises_and_contract(pair, field, value):
    context = build_context(*pair)
    result = answer(context)
    if field == "event_modality" and value == context[field]:
        value = "forecast"
    result[field] = value
    with pytest.raises(ValueError):
        validate_result(json.dumps(result), context)


def test_existing_ids_are_not_semantic_gold(pair):
    context = build_context(*pair)
    result = validate_result(json.dumps(answer(context)), context)
    assert result["reviewer_status"] == "ai_assisted_pending_review"
    assert result["independent_human"] is False
    rejected = answer(context, "thematic_needs_evidence")
    rejected["unsupported_premises"] = ["Commodity exposure unknown"]
    assert (
        validate_result(json.dumps(rejected), context)["decision"]
        == "thematic_needs_evidence"
    )


def test_inactive_flags_cannot_support_accepted_bridge(pair):
    profile, event, news, discovery = copy.deepcopy(pair)
    profile["raw"]["CL_PRODUCT_LOA_MARK"] = "0"
    context = build_context(profile, event, news, discovery)
    result = answer(context)
    result["company_feature_refs"] = ["profile:U_19717:raw.CL_PRODUCT_LOA_MARK"]
    with pytest.raises(ValueError, match="inactive company flag"):
        validate_result(json.dumps(result), context)
    result["decision"] = "no_match"
    assert validate_result(json.dumps(result), context)["decision"] == "no_match"


def test_forecast_and_missing_conditions_never_direct(pair):
    context = build_context(*pair)
    context["event_modality"] = "forecast"
    result = answer(context, "direct")
    result["realization_conditions"] = []
    with pytest.raises(ValueError, match="direct applicability"):
        validate_result(json.dumps(result), context)


def test_invalid_model_output_replays_as_unavailable_without_retry(pair, tmp_path):
    calls = []

    def complete(*args):
        calls.append(1)
        return "not JSON"

    result = review(*pair, storage=tmp_path, complete=complete, live=True)
    assert result["error"] == "verification_unavailable" and result["result"] is None
    assert review(*pair, storage=tmp_path)["cache_hit"]
    assert len(calls) == 1


def test_immutable_cache_resume_offline_and_invalidation(pair, tmp_path):
    calls = []

    def complete(body, pair_id):
        calls.append(pair_id)
        return json.dumps(answer(json.loads(body["messages"][1]["content"])))

    miss = review(
        *pair, storage=tmp_path, complete=lambda *a: pytest.fail("offline dispatch")
    )
    assert miss["status"] == "cache_miss_offline"
    trace = review(*pair, storage=tmp_path, live=True, complete=complete)
    assert trace["result"] and not trace["cache_hit"]
    path = tmp_path / "cache" / f"{trace['cache_key']}.json"
    original = path.read_bytes()
    replay = review(
        *pair, storage=tmp_path, complete=lambda *a: pytest.fail("replay dispatch")
    )
    assert replay["cache_hit"] and path.read_bytes() == original
    assert len(calls) == 1
    for settings in (
        {"model": "other-model"},
        {"reasoning_effort": "high"},
        {"max_tokens": 2000},
    ):
        assert (
            review(*pair, storage=tmp_path, **settings)["cache_key"]
            != trace["cache_key"]
        )
    for index in (0, 1, 2, 3):
        changed = list(copy.deepcopy(pair))
        if index == 0:
            changed[0]["raw"]["CITY"] += " changed"
        elif index == 1:
            changed[1].information_gaps.append("changed")
        elif index == 2:
            changed[2].lead += " additional saved source text"
        else:
            changed[3]["version"] = "discovery/2"
        assert review(*changed, storage=tmp_path)["cache_key"] != trace["cache_key"]
    corrupt = json.loads(original)
    corrupt["raw_response"] += " altered"
    path.write_text(json.dumps(corrupt), encoding="utf-8")
    with pytest.raises(ValueError, match="raw response mismatch"):
        review(*pair, storage=tmp_path)


def runner(tmp_path, *, remaining=200, outcome="ok", pricing=True, max_attempts=2):
    posts = []

    def dispatch(req):
        if req.method == "GET":
            return httpx.Response(
                200,
                json={
                    "info": {
                        "spend": 0,
                        "max_budget": remaining,
                        "models": [MODEL],
                        "budget_reset_at": "fixed",
                    }
                },
            )
        posts.append(req)
        if outcome == "timeout":
            raise httpx.ReadTimeout("test")
        return httpx.Response(
            200,
            json={
                "model": MODEL,
                "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
                "usage": {"total_tokens": 10},
            },
        )

    rates = (
        {
            "source": "gateway_model_metadata",
            "model": MODEL,
            "unit": "test-unit",
            "input_cost_per_token": 0.00001,
            "output_cost_per_token": 0.00001,
            "output_limit_includes_reasoning": True,
        }
        if pricing
        else None
    )
    client = httpx.Client(transport=httpx.MockTransport(dispatch))
    result = ControlledRunner(
        client=client,
        key="mock-secret",
        ledger=tmp_path / "ledger.sqlite3",
        output=tmp_path / "run",
        live=True,
        pricing=rates,
        budget_unit="test-unit",
        max_attempts=max_attempts,
    )
    return result, posts


def test_runner_opt_in_price_bound_floor_and_lock(pair, tmp_path):
    with pytest.raises(ValueError, match="live_disabled"):
        ControlledRunner(client=None, key=None, ledger=None, output=tmp_path)
    body = request(build_context(*pair), max_tokens=3000)
    blocked, posts = runner(tmp_path / "unknown", pricing=False)
    with pytest.raises(ValueError, match="pricing_unavailable"):
        blocked.complete(body, "pair")
    assert not posts
    blocked, posts = runner(tmp_path / "floor", remaining=70.01)
    with pytest.raises(ValueError, match="budget_margin"):
        blocked.complete(body, "pair")
    assert not posts
    active, posts = runner(tmp_path / "lock")
    with writer_lock(active.lock), pytest.raises(ValueError, match="another_writer"):
        active.complete(body, "pair")
    assert not posts


def test_runner_resume_count_budget_and_immutable_raw(pair, tmp_path):
    body = request(build_context(*pair), max_tokens=3000)
    active, posts = runner(tmp_path, max_attempts=1)
    assert active.complete(body, "pair") == "{}"
    before = {p.name: p.read_bytes() for p in active.output.glob("attempt*.json")}
    resumed, _ = runner(tmp_path, max_attempts=1)
    with pytest.raises(ValueError, match="attempt_limit"):
        resumed.complete(body, "pair")
    assert len(posts) == 1
    assert before == {
        p.name: p.read_bytes() for p in active.output.glob("attempt*.json")
    }
    assert "raw_api_response" in json.loads(
        next(active.output.glob("*-result.json")).read_text(encoding="utf-8")
    )
    assert "mock-secret" not in "".join(
        p.read_text(encoding="utf-8") for p in active.output.glob("*.json")
    )


def test_timeout_counts_once_no_retry_and_legacy_unknown_blocks(pair, tmp_path):
    body = request(build_context(*pair), max_tokens=3000)
    active, posts = runner(tmp_path / "timeout", outcome="timeout")
    with pytest.raises(ValueError, match="timeout"):
        active.complete(body, "pair")
    assert len(posts) == 1 and active.ledger.balance()["used"] == 1
    active, posts = runner(tmp_path / "legacy")
    active.ledger.reserve(
        run_id="earlier",
        bucket="analyst",
        model=MODEL,
        prompt_version="prior",
        case_id="x",
        stage="Analyst",
        gateway_remaining=200,
    )
    with pytest.raises(ValueError, match="unreconciled"):
        active.complete(body, "pair")
    assert not posts


def test_telemetry_is_per_run_offline_and_counts_unfinished(pair, tmp_path):
    active, posts = runner(tmp_path)
    assert active.telemetry()["attempts"] == 0
    active.complete(request(build_context(*pair), max_tokens=3000), "pair")
    original = active.telemetry()
    assert original["attempts"] == 1 and original["total_tokens"] == 10
    assert original["cost_upper_bound"] > 0 and original["latency_seconds"] >= 0
    assert original["unknown_spent"] == 0 and original["actual_cost"] is None
    reservation = next(active.output.glob("*-reservation.json"))
    value = json.loads(reservation.read_text(encoding="utf-8"))
    value["attempt_id"] = 999
    (active.output / "attempt-0999-reservation.json").write_text(
        json.dumps(value), encoding="utf-8"
    )
    active.gateway.client = None
    pending = active.telemetry()
    assert pending["attempts"] == 2 and pending["unknown_spent"] == 1
    assert pending["total_tokens"] == 10 and len(posts) == 1


def test_reserved_cost_across_runs_and_reasoning_unknown(pair, tmp_path):
    active, posts = runner(tmp_path, remaining=70.2)
    body = request(build_context(*pair), reasoning_effort="high", max_tokens=3000)
    with pytest.raises(ValueError, match="reasoning_setting_unverified"):
        active.complete(body, "pair")
    body.pop("reasoning_effort")
    rate = 0.15 / (
        len(json.dumps(body, ensure_ascii=False).encode()) + 4096 + body["max_tokens"]
    )
    active.pricing["input_cost_per_token"] = rate
    active.pricing["output_cost_per_token"] = rate
    active.complete(body, "pair")
    active.output = tmp_path / "other-run"
    active.output.mkdir()
    with pytest.raises(ValueError, match="budget_margin"):
        active.complete(body, "pair")
    assert len(posts) == 1


@pytest.mark.parametrize("priced", [False, True])
def test_metadata_preflight_is_readonly_scrubbed_and_fails_closed(tmp_path, priced):
    active, posts = runner(tmp_path)
    gets = []

    def metadata(req):
        gets.append(req.url.path)
        assert req.method == "GET"
        if req.url.path == "/v1/models":
            payload = {"data": [{"id": MODEL, "max_input_tokens": 1048576}]}
        elif req.url.path == "/model/info":
            fields = {"max_input_tokens": 1048576, "max_output_tokens": 1048576}
            if priced:
                fields.update(
                    input_cost_per_token=0.000001,
                    output_cost_per_token=0.000001,
                    currency="test-unit",
                    output_limit_includes_reasoning=True,
                    supported_reasoning_efforts=["low", "medium"],
                )
            payload = {
                "data": [
                    {
                        "model_name": MODEL,
                        "model_info": fields,
                        "litellm_params": {"api_key": "never-persist-this"},
                    }
                ]
            }
        else:
            payload = {
                "info": {
                    "spend": 0,
                    "max_budget": 200,
                    **({"currency": "test-unit"} if priced else {}),
                }
            }
        return httpx.Response(200, json=payload)

    active.gateway.client = httpx.Client(transport=httpx.MockTransport(metadata))
    if priced:
        active.preflight(reasoning_effort="medium")
        active.preflight(reasoning_effort="medium")
        with pytest.raises(ValueError, match="reasoning_setting_unverified"):
            active.preflight(reasoning_effort="high")
    else:
        with pytest.raises(ValueError, match="verified_gateway_pricing_unavailable"):
            active.preflight()
    assert len(gets) == 3 and not posts
    saved = next(active.output.glob("capabilities-*.json")).read_text(encoding="utf-8")
    assert "never-persist-this" not in saved and "api_key" not in saved
