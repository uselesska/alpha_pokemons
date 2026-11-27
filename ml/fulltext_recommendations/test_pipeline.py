"""Focused source, company, cache, cancellation and worker integration checks."""

import csv
import json
import threading
from copy import deepcopy

import httpx
import pytest

from ml.business_analysis_v1.live_smoke import Live
from ml.business_analysis_v1.research_ledger import Ledger
from ml.fulltext_recommendations import (
    assess_event,
    chunks,
    extract,
    features,
    process,
    run,
    validate_candidate,
)
from ml.fulltext_recommendations.contracts import Input, News
from ml.fulltext_recommendations.inference import ROOT, Inference
from ml.fulltext_recommendations.store import import_csv, publications
from ml.semantic_feed_v1.semantic import fingerprint, write_new


class Context:
    remaining_seconds = 120

    def __init__(self):
        self.cancelled = threading.Event()


@pytest.fixture
def item():
    profile = json.loads(
        (ROOT / "company_profiles_v1/results/company_profiles.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()[0]
    )
    return Input(
        schema_version="recommendation-input/1",
        job_id=1,
        company_id=profile["company_id"],
        role="cfo",
        pipeline_version="fulltext-role/1",
        news_input_version_id=1,
        company_profile_version_id=1,
        profile_schema_version="1.0",
        company_profile=profile,
        news=News(
            schema_version="news-fulltext/1",
            id="cbr_press_123456abcdef",
            source_id="cbr_press",
            url="https://cbr.ru/news/test",
            title="Банк России сохранил ключевую ставку",
            body="Банк России сохранил ключевую ставку. Условия кредитования остаются жёсткими.",
            published_at="2026-10-23T12:00:00Z",
            date_guessed=False,
            categories=[],
            text_origin="article",
        ),
    )


class FakeInference:
    """Schema-driven test responses; never stored as live evidence."""

    def __init__(
        self,
        decision="supported_conditional",
        bad_quote=False,
        critic="accept_for_review",
    ):
        self.decision, self.bad_quote, self.critic = decision, bad_quote, critic
        self.requests = []

    def complete(self, body):
        self.requests.append(body)
        name = body["response_format"]["json_schema"]["name"]
        data = json.loads(body["messages"][1]["content"])
        if name == "fulltext_event":
            return json.dumps(
                {
                    "schema_version": "fulltext-event/1",
                    "status": "ok",
                    "event_type": "key_rate",
                    "assertion_status": "occurred",
                    "subject": "Ключевая ставка",
                    "jurisdiction": "Россия",
                    "temporal_status": "Решение принято",
                    "information_gaps": [],
                    "facts": [
                        {
                            "field": "body",
                            "quote": "Выдуманная цитата"
                            if self.bad_quote
                            else data["body"][:40],
                            "assertion_status": "occurred",
                        }
                    ],
                },
                ensure_ascii=False,
            )
        if name == "semantic_decision":
            return json.dumps(
                {
                    "schema_version": "semantic-decision/1",
                    **{
                        k: data[k]
                        for k in ("pair_id", "event_id", "company_id", "event_modality")
                    },
                    "decision": self.decision,
                    "event_evidence_refs": [data["event_facts"][0]["id"]],
                    "company_feature_refs": [
                        f["id"]
                        for f in data["company_features"]
                        if f["path"] == "raw.CL_PRODUCT_LOA_MARK"
                    ],
                    "economic_bridge": "При пересмотре условий наблюдаемого кредитного продукта стоимость финансирования может измениться.",
                    "realization_conditions": [
                        "Условия действующих договоров неизвестны."
                    ],
                    "missing_evidence": [],
                    "unsupported_premises": [],
                    "short_rationale": "Наблюдается кредитный продукт, эффект условный.",
                    "reviewer_status": "ai_assisted_pending_review",
                    "independent_human": False,
                },
                ensure_ascii=False,
            )
        if name == "critic":
            return json.dumps({"findings": [], "decision": self.critic})
        if name == "event_scope":
            return json.dumps(
                {
                    "schema_version": "event-scope/1",
                    "breadth": getattr(self, "breadth", "economy_wide"),
                    "affected": getattr(self, "affected", []),
                    "goods": [],
                    "geography": [],
                    "gaps": [],
                },
                ensure_ascii=False,
            )
        context = data["context"]
        n, f = context["facts"][0], context["company_features"][0]
        claim = {
            "text": "При пересмотре условий кредита возможны изменения финансового плана.",
            "evidence_ids": [n["id"], f["id"]],
            "feature_ids": [f["id"]],
            "status": "hypothesis",
        }
        draft = {
            "schema_version": "analysis-draft/2",
            "outcome": "substantive_analysis",
            "confirmed_facts": [
                {
                    "text": n["text"],
                    "evidence_ids": [n["id"]],
                    "status": "supported",
                    "assertion_status": n["assertion_status"],
                }
            ],
            **{
                s: [deepcopy(claim)]
                for s in (
                    "personalized_conclusions",
                    "mechanism",
                    "consequences",
                    "risks",
                    "opportunities",
                )
            },
            "actions": [
                {
                    "text": "Какие условия пересмотра договора нужно проверить?",
                    "status": "question",
                    "evidence_ids": [f["id"]],
                }
            ],
            "bank_view": [],
            "assumptions": [],
            "data_gaps": context["data_gaps"],
            "acknowledged_gap_ids": [g["id"] for g in context["gaps"]],
            "uncertainty": ["Условия договоров неизвестны."],
            "refusal": None,
        }
        return json.dumps(draft, ensure_ascii=False)


@pytest.mark.parametrize(
    ("enabled", "initial", "followup", "expected_status", "expected_decision"),
    [
        (
            False,
            "thematic_needs_evidence",
            "supported_conditional",
            None,
            "thematic_needs_evidence",
        ),
        (
            True,
            "supported_conditional",
            "supported_conditional",
            None,
            "supported_conditional",
        ),
        (
            True,
            "thematic_needs_evidence",
            "supported_conditional",
            "supported_conditional",
            "supported_conditional",
        ),
        (True, "no_match", "no_match", "rejection_retained", "no_match"),
        (True, "no_match", "bad_reference", "validation_failed", "no_match"),
        (True, "no_match", "timeout", "inference_failed", "no_match"),
        (True, "no_match", "direct", "rejection_retained", "no_match"),
        (
            True,
            "verification_unavailable",
            "supported_conditional",
            None,
            "verification_unavailable",
        ),
    ],
)
def test_glm_rule_recheck_requires_valid_rejection_and_preserves_audit(
    item, monkeypatch, enabled, initial, followup, expected_status, expected_decision
):
    class InferenceFixture(FakeInference):
        def complete(self, body):
            context = json.loads(body["messages"][1]["content"])
            if "rule_recheck" not in context:
                self.decision = initial
                return super().complete(body)
            if followup == "timeout":
                self.requests.append(body)
                raise ValueError("gateway_timeout")
            self.decision = (
                "supported_conditional" if followup == "bad_reference" else followup
            )
            response = json.loads(super().complete(body))
            if followup == "bad_reference":
                response["event_evidence_refs"] = ["missing"]
            if followup == "direct":
                response["realization_conditions"] = []
            return json.dumps(response)

    monkeypatch.setenv("ML_DISCOVERY_LLM_MODE", "low_20k")
    monkeypatch.delenv("ML_LLM_MODEL", raising=False)
    if enabled:
        monkeypatch.setenv("ML_SEMANTIC_RULE_RECHECK", "1")
    else:
        monkeypatch.delenv("ML_SEMANTIC_RULE_RECHECK", raising=False)
    event = extract(item.news, FakeInference())[0]
    inference = InferenceFixture()
    result, trace, errors = assess_event(
        item, event, features(item.company_profile), inference
    )
    assert result["result"]["decision"] == expected_decision
    assert errors == []
    assert len(inference.requests) == (2 if expected_status else 1)
    assert "rule_recheck" not in json.loads(
        inference.requests[0]["messages"][1]["content"]
    )
    assert fingerprint(trace["identity"]) == trace["cache_key"]
    if expected_status:
        audit = trace["rule_recheck"]
        second = inference.requests[1]
        assert inference.requests[0]["model"] == "z-ai/glm-5.3-flash"
        assert inference.requests[0]["reasoning_effort"] == "low"
        assert second["model"] == "deepseek/deepseek-v4.1-flash"
        assert "reasoning_effort" not in second and "thinking" not in second
        assert second["max_tokens"] == inference.requests[0]["max_tokens"]
        assert second["response_format"] == inference.requests[0]["response_format"]
        assert audit["status"] == expected_status
        assert audit["initial_decision"] == initial
        assert audit["rule"]["kind"] == "financing_terms"
        assert (
            json.loads(second["messages"][1]["content"])["rule_recheck"][
                "initial_decision"
            ]
            == initial
        )


def test_vertical_slice_and_worker_process(item, monkeypatch, tmp_path):
    output, trace = run(item, FakeInference())
    assert output["outcome"] == "candidate"
    card = output["candidate"]
    validate_candidate(card, item)
    assert card["verification_status"] == "review_required"
    assert trace["published"] is False
    assert card["ml_payload"]["business_analysis"]["findings"] == []
    fake = FakeInference()
    fake.storage = tmp_path
    fake.close = lambda: None
    monkeypatch.setattr("ml.fulltext_recommendations.Inference", lambda *a, **kw: fake)
    assert process(item.model_dump(), Context()) == output


@pytest.mark.parametrize(
    "decision,outcome",
    [("no_match", "not_relevant"), ("thematic_needs_evidence", "insufficient_data")],
)
def test_negative_pairs(item, decision, outcome):
    fake = FakeInference(decision)
    assert run(item, fake)[0] == {"outcome": outcome}
    assert len(fake.requests) == 2


def test_critic_refusal_is_not_candidate(item):
    assert run(item, FakeInference(critic="revise"))[0] == {
        "outcome": "insufficient_data"
    }


def test_fabricated_quote_rejected(item):
    with pytest.raises(ValueError, match="event_quote_not_in_source"):
        extract(item.news, FakeInference(bad_quote=True))


def test_company_identity_rejected_before_dispatch(item):
    item.company_id = "U_999"
    fake = FakeInference()
    with pytest.raises(ValueError, match="identity_mismatch"):
        run(item, fake)
    assert not fake.requests


def test_tail_and_offsets(item):
    item.news.body = "А" * 61000 + " Последнее важное предложение."
    fake = FakeInference()
    events = extract(item.news, fake)
    assert len(events) > 6
    for event in events:
        for fact in event["facts"]:
            assert item.news.body[fact["start"] : fact["end"]] == fact["quote"]
    source = json.loads(fake.requests[-1]["messages"][1]["content"])
    assert source["body"].endswith("Последнее важное предложение.")
    assert all(len(text) <= 10000 for _, text in chunks(item.news.body))


def test_cache_offline_integrity_and_cancellation(tmp_path):
    inference = Inference(Context(), storage=tmp_path)
    body = {"request": "test"}
    path = tmp_path / "cache" / (fingerprint(body) + ".json")
    write_new(
        path,
        {"request": body, "response": "paid", "response_hash": fingerprint("paid")},
    )
    assert inference.complete(body) == "paid"
    with pytest.raises(ValueError, match="offline_cache_miss"):
        inference.complete({"changed": True})
    inference.context.cancelled.set()
    with pytest.raises(ValueError, match="deadline_or_cancellation"):
        inference.complete(body)


def test_uncertain_paid_attempt_not_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "ml.fulltext_recommendations.inference.LEDGER", tmp_path / "unavailable.sqlite3"
    )
    body = {"request": "test"}
    write_new(tmp_path / "attempted" / (fingerprint(body) + ".json"), {})
    inference = Inference(Context(), live=True, storage=tmp_path)
    with pytest.raises(ValueError, match="paid_attempt_requires_reconciliation"):
        inference.complete(body)


def test_budget_admission_refusal_can_resume(tmp_path, monkeypatch):
    ledger = tmp_path / "ledger.sqlite3"
    Ledger(ledger)
    monkeypatch.setattr("ml.fulltext_recommendations.inference.LEDGER", ledger)
    monkeypatch.setattr(
        "ml.fulltext_recommendations.inference.api_key", lambda: "test-key"
    )

    class Runner:
        calls = 0

        def __init__(self, **kwargs):
            pass

        def preflight(self, **kwargs):
            pass

        def complete(self, body, key):
            Runner.calls += 1
            if Runner.calls == 1:
                raise ValueError("gateway_budget_margin_exhausted")
            return "resumed"

    monkeypatch.setattr(
        "ml.fulltext_recommendations.inference.ControlledRunner", Runner
    )
    inference = Inference(Context(), live=True, storage=tmp_path)
    try:
        with pytest.raises(ValueError, match="gateway_budget_margin_exhausted"):
            inference.complete({"body": "test"})
        assert inference.complete({"body": "test"}) == "resumed"
    finally:
        inference.close()


def test_gateway_timeout_is_spent_and_never_retried(tmp_path, monkeypatch):
    from ml.semantic_feed_v1.semantic import MODEL

    posts = []

    def respond(request):
        if request.method == "POST":
            posts.append(request)
            raise httpx.ReadTimeout("test timeout", request=request)
        if request.url.path == "/key/info":
            data = {
                "info": {
                    "spend": 0,
                    "max_budget": 500,
                    "models": [MODEL],
                    "budget_reset_at": "tomorrow",
                }
            }
        elif request.url.path == "/v1/models":
            data = {"data": [{"id": MODEL}]}
        else:
            data = {"data": [{"model_name": MODEL, "model_info": {}}]}
        return httpx.Response(200, json=data)

    original_client = httpx.Client
    monkeypatch.setattr(
        "ml.fulltext_recommendations.inference.LEDGER", tmp_path / "ledger.sqlite3"
    )
    monkeypatch.setattr(
        "ml.fulltext_recommendations.inference.api_key", lambda: "test-key"
    )
    monkeypatch.setattr(
        "ml.fulltext_recommendations.inference.httpx.Client",
        lambda **kw: original_client(transport=httpx.MockTransport(respond), **kw),
    )
    inference = Inference(Context(), live=True, storage=tmp_path)
    body = {"model": MODEL, "reasoning_effort": "high", "max_tokens": 100}
    try:
        with pytest.raises(ValueError, match="timeout"):
            inference.complete(body)
        with pytest.raises(ValueError, match="paid_attempt_requires_reconciliation"):
            inference.complete(body)
        assert len(posts) == 1
    finally:
        inference.close()


def test_csv_append_versions_keep_full_body(item, tmp_path):
    path = tmp_path / "news.csv"
    row = item.news.model_dump(exclude={"schema_version"})
    row["body"] = "Длинный полный текст\n" * 400
    row["categories"] = "null"

    def save():
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(row))
            writer.writeheader()
            writer.writerow(row)

    save()
    directory = tmp_path / "store"
    assert import_csv(path, directory)["added"] == 1
    assert import_csv(path, directory)["added"] == 0
    assert publications(directory)[0]["news"]["body"] == row["body"]
    original = publications(directory)[0]
    row["fetch_error"] = "transient_metadata_change"
    save()
    assert import_csv(path, directory)["added"] == 0
    assert publications(directory)[0] == original
    row["body"] += "Новая версия"
    save()
    assert import_csv(path, directory)["versions"] == 2


@pytest.mark.parametrize(
    "spend,valid", [(-7e-15, True), (-1, False), (float("nan"), False)]
)
def test_gateway_roundoff_only(tmp_path, spend, valid):
    transport = httpx.MockTransport(
        lambda r: httpx.Response(
            200,
            json={
                "info": {
                    "spend": spend,
                    "max_budget": 500,
                    "budget_reset_at": "tomorrow",
                }
            },
        )
    )
    with httpx.Client(transport=transport) as client:
        live = Live(client, "test-key", Ledger(tmp_path / "ledger.sqlite3"), tmp_path)
        if valid:
            assert live.balance() == 500
        else:
            with pytest.raises(ValueError, match="gateway_balance_unavailable"):
                live.balance()


def test_cancelled_process_fails_closed(item):
    context = Context()
    context.cancelled.set()
    assert process(item.model_dump(), context) == {"outcome": "insufficient_data"}


def test_role_changes_analysis_input_not_applicability(item):
    cfo = FakeInference()
    first, _ = run(item, cfo)
    item.role = "ceo"
    ceo = FakeInference()
    second, _ = run(item, ceo)
    assert cfo.requests[1] == ceo.requests[1]
    assert cfo.requests[2] != ceo.requests[2]
    assert first["candidate"]["facts"] == second["candidate"]["facts"]
    assert (
        second["candidate"]["ml_payload"]["business_analysis"]["context"]["role"]
        == "ceo"
    )


def test_bad_semantic_bridge_stays_insufficient_after_explicit_revision(item):
    class Unsupported(FakeInference):
        def complete(self, body):
            raw = super().complete(body)
            if body["response_format"]["json_schema"]["name"] == "semantic_decision":
                result = json.loads(raw)
                result["unsupported_premises"] = [
                    "Неподтверждённая валютная экспозиция"
                ]
                return json.dumps(result)
            return raw

    fake = Unsupported()
    output, trace = run(item, fake)
    assert output == {"outcome": "insufficient_data"}
    assert len(fake.requests) == 3
    assert trace["analyses"] == []
    assert trace["decisions"][-1]["error"] == "semantic_revision_validation_failed"


def test_unrelated_live_lock_does_not_block_cached_replay(tmp_path):
    from ml.event_corpus_v1.locking import writer_lock

    inference = Inference(Context(), storage=tmp_path)
    body = {"request": "already-paid"}
    path = tmp_path / "cache" / (fingerprint(body) + ".json")
    write_new(
        path,
        {"request": body, "response": "cached", "response_hash": fingerprint("cached")},
    )
    with writer_lock(path.parent / "different-request.guard"):
        assert inference.complete(body) == "cached"
