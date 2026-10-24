"""Offline presentation safety: no role-dependent truth, no silent overlay, no calls."""

import copy
import json

import pytest

from .personalized import (
    analyst_context,
    attach_analysis,
    compose_feed,
    decision_layer,
    run_analyst,
)
from .semantic import fingerprint


@pytest.fixture
def run():
    context = {
        "pair_id": "U_1:n1",
        "company_id": "U_1",
        "event_id": "n1",
        "news_id": "n1",
        "event_type": "labour_market",
        "event_status": "event",
        "event_modality": "forecast",
        "source": {"published_at": "2026-10-22", "url": "https://example.org/news"},
        "event_facts": [
            {
                "id": "news:n1:fact:0",
                "quote": "Прогноз роста МРОТ",
                "field": "title",
                "source_ref": "news:n1",
                "url": "https://example.org/news",
                "assertion_status": "forecast",
            }
        ],
        "source_excerpts": [],
        "company_features": [
            {
                "id": "profile:U_1:raw.AMOUNT_WORKERS_FNS_GRADATION",
                "path": "raw.AMOUNT_WORKERS_FNS_GRADATION",
                "value": "100-250",
                "observed_active": None,
                "source": {
                    "file": "companies.csv",
                    "source_row": 1,
                    "column": "AMOUNT_WORKERS_FNS_GRADATION",
                    "sha256": "frozen",
                },
            }
        ],
        "limitations": ["Размер фонда оплаты труда неизвестен"],
    }
    result = {
        "schema_version": "semantic-decision/1",
        "pair_id": "U_1:n1",
        "company_id": "U_1",
        "event_id": "n1",
        "event_modality": "forecast",
        "decision": "supported_conditional",
        "event_evidence_refs": ["news:n1:fact:0"],
        "company_feature_refs": [context["company_features"][0]["id"]],
        "economic_bridge": "При реализации меры могут измениться расходы работодателя на оплату труда.",
        "realization_conditions": [
            "Мера будет принята",
            "В компании есть зарплаты около минимума",
        ],
        "missing_evidence": ["Распределение зарплат неизвестно"],
        "unsupported_premises": [],
        "short_rationale": "Подтверждены работники, а не размер эффекта.",
        "reviewer_status": "ai_assisted_pending_review",
        "independent_human": False,
    }
    raw = json.dumps(result)
    identity = {
        "context": context,
        "request": {"model": "offline-test"},
        "matcher_version": "semantic/1",
        "prompt_version": "semantic-prompt/1",
        "schema_version": "semantic-decision/1",
    }
    trace = {
        "identity": identity,
        "context": context,
        "result": result,
        "error": None,
        "raw_response": raw,
        "raw_fingerprint": fingerprint(raw),
        "cache_key": fingerprint(identity),
    }
    return {
        "run_id": "a" * 32,
        "company_id": "U_1",
        "pairs": [
            {
                "pair_id": "U_1:n1",
                "company_id": "U_1",
                "news_id": "n1",
                "event_type": "labour_market",
            }
        ],
        "news": {
            "n1": {
                "id": "n1",
                "title": "Прогноз роста МРОТ",
                "url": "https://example.org/news",
            }
        },
        "reviews": {"U_1:n1": trace},
    }


def test_roles_preserve_applicability_conditions_and_evidence(run):
    before = copy.deepcopy(run)
    feeds = [
        compose_feed(run, role=r, version="validated-v1")
        for r in ("ceo", "cfo", "treasurer")
    ]
    assert len({f["applicability_fingerprint"] for f in feeds}) == 1
    cards = [f["tiers"]["supported_relevance"][0] for f in feeds]
    assert len({tuple(c["management_questions"]) for c in cards}) == 3
    assert all(
        c["realization_conditions"] == cards[0]["realization_conditions"] for c in cards
    )
    assert all(c["bank_position"]["status"] == "unavailable" for c in cards)
    assert all(c["analyst_context"]["bank_position"] == [] for c in cards)
    assert all(c["analyst_context"]["role"] == c["role"] for c in cards)
    assert all(f["inference_attempts"] == 0 for f in feeds)
    assert run == before


def test_raw_and_reviewed_layers_cannot_silently_replace_validated(run):
    trace = run["reviews"]["U_1:n1"]
    reviewed = {**trace["result"], "decision": "thematic_needs_evidence"}
    trace["ai_review"] = {
        "reviewed_result": reviewed,
        "cache_key": trace["cache_key"],
        "pair_id": trace["context"]["pair_id"],
        "review_notes": "AI-assisted withheld",
    }
    assert (
        compose_feed(run, version="validated-v1")["counts"]["supported_relevance"] == 1
    )
    assert compose_feed(run, version="reviewed")["counts"]["for_investigation"] == 1
    raw = compose_feed(run, version="raw")
    assert raw["counts"]["supported_relevance"] == 0
    assert raw["counts"]["for_investigation"] == 1
    with pytest.raises(ValueError, match="unvalidated"):
        run_analyst(
            trace,
            role="cfo",
            complete=lambda *_: pytest.fail("paid call"),
            version="raw",
        )


def test_rejected_and_missing_evidence_stay_visible_with_empty_supported_feed(run):
    trace = run["reviews"]["U_1:n1"]
    trace.update(result=None, error="verification_unavailable")
    trace["raw_response"] = "not JSON"
    feed = compose_feed(run, version="validated-v1")
    assert feed["empty_reason"]
    assert feed["counts"] == {
        "supported_relevance": 0,
        "for_investigation": 0,
        "rejected_unavailable": 1,
    }
    assert (
        feed["tiers"]["rejected_unavailable"][0]["business_analysis"]["published"]
        is False
    )


def test_analyst_boundary_preserves_unknowns_and_blocks_unsupported_principal(run):
    trace = run["reviews"]["U_1:n1"]
    result = trace["result"]
    context = analyst_context(trace, result, "ceo")
    assert context.facts[0].text == "Прогноз роста МРОТ"
    assert context.facts[0].assertion_status == "forecast"
    assert set(result["realization_conditions"] + result["missing_evidence"]) <= set(
        context.data_gaps
    )
    bad = {**result, "unsupported_premises": ["Кредит компании выдуман"]}
    with pytest.raises(ValueError, match="principal"):
        analyst_context(trace, bad, "cfo")
    bad = {**result, "company_id": "other"}
    with pytest.raises(ValueError, match="identity"):
        analyst_context(trace, bad, "cfo")


def test_existing_analyst_gate_blocks_fabricated_financial_facts(run):
    trace = run["reviews"]["U_1:n1"]
    calls = []

    def complete(request):
        calls.append(request)
        context = analyst_context(trace, trace["result"], "cfo")
        claim = {
            "text": "У компании убыток 1000000 рублей",
            "evidence_ids": [context.facts[0].id],
            "feature_ids": [],
            "status": "supported",
            "assertion_status": "occurred",
            "source_numbers": [],
        }
        return json.dumps(
            {
                "schema_version": "analysis-draft/2",
                "confirmed_facts": [claim],
                "personalized_conclusions": [],
                "mechanism": [],
                "consequences": [],
                "risks": [],
                "opportunities": [],
                "actions": [],
                "bank_view": [],
                "assumptions": [],
                "data_gaps": context.data_gaps,
                "outcome": "substantive_analysis",
                "acknowledged_gap_ids": [g.id for g in context.gaps],
                "uncertainty": ["Условия неизвестны"],
                "refusal": None,
            }
        )

    output = run_analyst(trace, role="cfo", complete=complete, version="validated-v1")
    assert (
        len(calls) == 1
    )  # Existing gate prevents dispatching Critic on invalid evidence.
    assert output["verification_status"] == "revise"
    assert output["deterministic_findings"]
    assert output["published"] is False
    attached = attach_analysis(
        run, pair_id="U_1:n1", role="cfo", analysis=output, version="validated-v1"
    )
    card = compose_feed(attached, role="cfo", version="validated-v1")["tiers"][
        "supported_relevance"
    ][0]
    assert card["business_analysis"]["status"] == "blocked_by_gate"
    assert card["business_analysis"]["findings"] == output["deterministic_findings"]
    assert "draft" not in card["business_analysis"]
    assert card["business_analysis"]["published"] is False
    assert "business_analyses" not in run
    assert attached["business_analyses"]["validated-v1"]["U_1:n1"]["cfo"] == output
    with pytest.raises(ValueError, match="context differs"):
        attach_analysis(
            run, pair_id="U_1:n1", role="ceo", analysis=output, version="validated-v1"
        )
    forged = {**output, "verification_status": "accept_for_review"}
    with pytest.raises(ValueError, match="recomputed Gate"):
        attach_analysis(
            run, pair_id="U_1:n1", role="cfo", analysis=forged, version="validated-v1"
        )


def test_tampered_saved_result_not_reused(run):
    trace = run["reviews"]["U_1:n1"]
    trace["result"]["economic_bridge"] = "Changed saved output"
    assert decision_layer(trace, "validated-v1")["result"] is None


def test_operations_is_feed_only_and_does_not_extend_shared_analyst_role(run):
    output = compose_feed(run, role="operations", version="validated-v1")
    card = output["tiers"]["supported_relevance"][0]
    assert card["role_reading_priority"] == 1
    assert card["business_analysis"]["status"] == "unsupported_experimental_role"
    assert "analyst_context" not in card
    assert (
        compose_feed(run, role="ceo", version="validated-v1")["tiers"][
            "supported_relevance"
        ][0]["role_reading_priority"]
        == 1
    )
    assert (
        compose_feed(run, role="treasurer", version="validated-v1")["tiers"][
            "supported_relevance"
        ][0]["role_reading_priority"]
        == 0
    )


def test_personalized_http_route_is_read_only_and_validates_role(
    run, tmp_path, monkeypatch
):
    import threading
    from http.server import ThreadingHTTPServer
    from types import SimpleNamespace

    import httpx

    from ml.semantic_feed_v1 import service as service_module
    from ml.workflow_inspector_v1.__main__ import make_handler

    saved_service = service_module.SemanticService(SimpleNamespace(), tmp_path)
    saved_service.save(run)
    monkeypatch.setattr(
        service_module, "SemanticService", lambda pipeline: saved_service
    )
    original = saved_service.load(run["run_id"])
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), make_handler(SimpleNamespace())
    ) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        address = f"http://127.0.0.1:{server.server_port}/api/semantic/feed"
        try:
            with httpx.Client() as client:
                response = client.get(
                    address,
                    params={
                        "run_id": run["run_id"],
                        "version": "validated-v1",
                        "role": "cfo",
                    },
                )
                assert response.status_code == 200
                assert response.json()["counts"]["supported_relevance"] == 1
                assert response.json()["inference_attempts"] == 0
                assert (
                    client.get(
                        address, params={"run_id": run["run_id"], "role": "invented"}
                    ).status_code
                    == 404
                )
                assert (
                    client.get(address, params={"run_id": "../bad"}).status_code == 404
                )
        finally:
            server.shutdown()
    assert saved_service.load(run["run_id"]) == original


@pytest.fixture
def real_saved_run():
    from pathlib import Path

    from .semantic import MODEL, PROMPT_VERSION, SCHEMA_VERSION, VERSION, request

    fixture = json.loads(
        Path(__file__)
        .with_name("validation-v2-fixtures.json")
        .read_text(encoding="utf-8")
    )
    case = next(
        c
        for c in fixture["cases"]
        if c["case_id"] == "P04" and c["reasoning_effort"] == "high"
    )
    context = copy.deepcopy(case["context"])
    identity = {
        "context": context,
        "request": request(
            context, model=MODEL, reasoning_effort=case["reasoning_effort"]
        ),
        "matcher_version": VERSION,
        "prompt_version": PROMPT_VERSION,
        "schema_version": SCHEMA_VERSION,
    }
    assert fingerprint(identity) == case["cache_key"]
    trace = {
        "identity": identity,
        "cache_key": case["cache_key"],
        "context": context,
        "raw_response": case["raw_response"],
        "raw_fingerprint": case["raw_fingerprint"],
        "result": None,
        "error": "verification_unavailable",
    }
    return {
        "run_id": "f" * 32,
        "company_id": context["company_id"],
        "reviews": {context["pair_id"]: trace},
        "pairs": [
            {
                "pair_id": context["pair_id"],
                "company_id": context["company_id"],
                "news_id": context["news_id"],
                "event_type": context["event_type"],
            }
        ],
        "news": {
            context["news_id"]: {
                "id": context["news_id"],
                **context["source"],
                "title": context["source_excerpts"][0]["quote"],
            }
        },
    }


def test_real_saved_raw_v1_v2_preserve_different_layers(real_saved_run):
    before = copy.deepcopy(real_saved_run)
    assert (
        compose_feed(real_saved_run, version="validated-v1")["counts"][
            "supported_relevance"
        ]
        == 0
    )
    assert (
        compose_feed(real_saved_run, version="raw")["counts"]["supported_relevance"]
        == 0
    )
    v2 = compose_feed(real_saved_run, version="validated-v2")
    assert v2["counts"]["supported_relevance"] == 1
    card = v2["tiers"]["supported_relevance"][0]
    assert (
        card["analyst_context"]["facts"][0]["assertion_status"]
        == card["event_modality"]
    )
    assert card["validation_overlay"]["changes"]
    assert card["business_analysis"]["status"] == "not_generated"
    assert real_saved_run == before


@pytest.mark.parametrize("version", ["raw", "validated-v1", "validated-v2", "reviewed"])
@pytest.mark.parametrize("mutation", ["cache_key", "raw", "identity_context"])
def test_real_trace_integrity_required_in_every_layer(
    real_saved_run, version, mutation
):
    trace = next(iter(real_saved_run["reviews"].values()))
    if mutation == "cache_key":
        trace["cache_key"] = "wrong"
    elif mutation == "raw":
        trace["raw_response"] += " "
    else:
        trace["context"] = {**trace["context"], "company_id": "other"}
    assert decision_layer(trace, version)["result"] is None


@pytest.mark.parametrize("mutation", ["cache_key", "pair_id"])
def test_review_overlay_is_bound_to_exact_saved_cache_and_pair(
    real_saved_run, mutation
):
    trace = next(iter(real_saved_run["reviews"].values()))
    reviewed = decision_layer(trace, "validated-v2")["result"]
    trace["ai_review"] = {
        "reviewed_result": reviewed,
        "cache_key": trace["cache_key"],
        "pair_id": trace["context"]["pair_id"],
    }
    assert decision_layer(trace, "reviewed")["result"]
    trace["ai_review"][mutation] = "other"
    assert decision_layer(trace, "reviewed")["result"] is None


def test_ui_discards_stale_feed_responses():
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable for asynchronous UI regression")
    source = Path("ml/workflow_inspector_v1/semantic.js").read_text()
    refresh = source[
        source.index("let personalizedFeed") : source.index("function renderSemantic()")
    ]
    script = """
const vm = require('vm');
const pending = [], rendered = [];
const controls = {'semantic-role':{value:'ceo'}, 'semantic-layer':{value:'validated-v2'}};
const ctx = vm.createContext({URLSearchParams, semanticRun:{run_id:'old'}, $:id => controls[id], api:q=>new Promise(resolve=>pending.push(resolve)), renderSemantic:()=>rendered.push(vm.runInContext('personalizedFeed.run_id',ctx))});
vm.runInContext(SOURCE,ctx);
(async()=>{
 const old = vm.runInContext('refreshSemantic()',ctx);
 ctx.semanticRun = {run_id:'new'};
 controls['semantic-role'].value='cfo';
 const current = vm.runInContext('refreshSemantic()',ctx);
 pending[1]({run_id:'new'}); await current;
 pending[0]({run_id:'old'}); await old;
 if (vm.runInContext('personalizedFeed.run_id',ctx)!=='new' || JSON.stringify(rendered)!=='["new"]') process.exit(1);
})().catch(()=>process.exit(2));
""".replace("SOURCE", json.dumps(refresh))
    subprocess.run([node, "-e", script], check=True, timeout=10)


@pytest.fixture
def accepted_test_analysis(run):
    """Synthetic contract fixture only; not an economic judgment or paid response."""
    trace = run["reviews"]["U_1:n1"]
    context = analyst_context(trace, trace["result"], "cfo")
    fact = context.facts[0]
    feature = context.company_features[0]
    analytical = {
        "text": "При реализации меры возможен канал расходов на оплату труда.",
        "evidence_ids": [fact.id, feature.id],
        "feature_ids": [feature.id],
        "status": "hypothesis",
        "assertion_status": "uncertain",
    }
    draft = {
        "schema_version": "analysis-draft/2",
        "confirmed_facts": [
            {
                "text": fact.text,
                "evidence_ids": [fact.id],
                "feature_ids": [],
                "status": "supported",
                "assertion_status": fact.assertion_status,
            }
        ],
        "personalized_conclusions": [analytical],
        "mechanism": [analytical],
        "consequences": [analytical],
        "risks": [],
        "opportunities": [],
        "actions": [],
        "bank_view": [],
        "assumptions": [],
        "data_gaps": context.data_gaps,
        "outcome": "substantive_analysis",
        "acknowledged_gap_ids": [g.id for g in context.gaps],
        "uncertainty": ["Применимость и эффект неизвестны"],
        "refusal": None,
    }
    responses = iter(
        [
            json.dumps(draft),
            json.dumps({"findings": [], "decision": "accept_for_review"}),
        ]
    )
    result = run_analyst(
        trace, role="cfo", version="validated-v1", complete=lambda *_: next(responses)
    )
    assert result["verification_status"] == "accept_for_review"
    return result


def test_accepted_attachment_requires_original_request_response_and_critic(
    run, accepted_test_analysis
):
    attached = attach_analysis(
        run,
        pair_id="U_1:n1",
        role="cfo",
        analysis=accepted_test_analysis,
        version="validated-v1",
    )
    card = compose_feed(attached, version="validated-v1")["tiers"][
        "supported_relevance"
    ][0]
    assert card["business_analysis"]["status"] == "model_draft_pending_human_review"
    assert card["business_analysis"]["published"] is False


@pytest.mark.parametrize(
    "mutation",
    [
        "final_draft",
        "semantic_review",
        "critic_context",
        "critic_draft",
        "analysis_model",
        "generation_settings",
    ],
)
def test_edited_saved_analysis_cannot_be_attached_as_model_approved(
    run, accepted_test_analysis, mutation
):
    analysis = copy.deepcopy(accepted_test_analysis)
    if mutation == "final_draft":
        analysis["final_draft"]["uncertainty"] = ["Changed saved draft"]
    elif mutation == "semantic_review":
        analysis["semantic_review"]["findings"] = [
            {"code": "edited", "path": "x", "detail": "Inserted"}
        ]
    elif mutation in ("critic_context", "critic_draft"):
        body = json.loads(analysis["critic"]["request"]["messages"][1]["content"])
        if mutation == "critic_context":
            body["context"]["company_id"] = "other"
        else:
            body["draft"]["uncertainty"] = ["Other draft"]
        analysis["critic"]["request"]["messages"][1]["content"] = json.dumps(body)
    elif mutation == "analysis_model":
        analysis["analysis"]["request"]["model"] = "other"
    else:
        analysis["generation_settings"] = {"max_tokens": None}
    with pytest.raises(ValueError):
        attach_analysis(
            run, pair_id="U_1:n1", role="cfo", analysis=analysis, version="validated-v1"
        )


def test_nondefault_generation_settings_survive_analysis_attachment(
    run, accepted_test_analysis
):
    responses = iter(
        [
            accepted_test_analysis["analysis"]["response"],
            accepted_test_analysis["critic"]["response"],
        ]
    )
    settings = {"max_tokens": None}
    output = run_analyst(
        run["reviews"]["U_1:n1"],
        role="cfo",
        version="validated-v1",
        complete=lambda *_: next(responses),
        generation_settings=settings,
    )
    settings["max_tokens"] = 1
    assert output["generation_settings"] == {"max_tokens": None}
    attached = attach_analysis(
        run, pair_id="U_1:n1", role="cfo", analysis=output, version="validated-v1"
    )
    assert (
        compose_feed(attached, version="validated-v1")["tiers"]["supported_relevance"][
            0
        ]["business_analysis"]["status"]
        == "model_draft_pending_human_review"
    )


@pytest.mark.parametrize("mutation", ["company", "pair", "news", "category"])
def test_intact_trace_cannot_be_assigned_to_another_saved_pair(run, mutation):
    trace = run["reviews"]["U_1:n1"]
    assert decision_layer(trace, "validated-v1")["result"]
    if mutation == "company":
        run["company_id"] = run["pairs"][0]["company_id"] = "other"
    elif mutation == "pair":
        run["pairs"][0]["pair_id"] = "another-pair"
        run["reviews"] = {"another-pair": trace}
    elif mutation == "news":
        run["pairs"][0]["news_id"] = "another-news"
        run["news"]["another-news"] = {**run["news"]["n1"], "id": "another-news"}
    else:
        run["pairs"][0]["event_type"] = "currency"
    feed = compose_feed(run, version="validated-v1")
    assert feed["counts"]["supported_relevance"] == 0
    assert feed["counts"]["rejected_unavailable"] == 1
