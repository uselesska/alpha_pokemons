"""Offline counterfactuals and experiment isolation; not live quality labels."""

import json

import pytest

from .human_review import worksheets


def test_review_numbers_preserve_grouped_amount_and_timestamp():
    raw = json.dumps(
        {"confirmed_facts": [{"text": "Salary 112 279 rubles at 2026-10-21T13:19:03Z"}]}
    )
    _, numbers = worksheets(raw)
    assert [n["mention"] for n in numbers] == ["112 279", "2026-10-21T13:19:03Z"]


def test_previous_packet_keeps_legacy_numeric_segmentation():
    from .human_review import HERE, labels, read

    key = read(HERE / "SEALED_KEY_035.json")
    _, pending = labels(HERE / "HUMAN_REVIEW_PACKET_035.md", key)
    assert len(pending) == 24
    raw = json.dumps({"confirmed_facts": [{"text": "112 279 at 2026-10-21T13:19:03Z"}]})
    assert len(worksheets(raw, numeric_version=1)[1]) == 6


def test_context_filter_preserves_evidence_and_unknown_critical_limitations():
    from .causal_research import PLAN
    from .contracts import Gap, parse_context
    from .evidence import relevant_context
    from .human_review import read

    for case in read(PLAN)["context_cases"]:
        original = parse_context(case["context"])
        original.gaps += [
            Gap(id="unreviewed", explanation="Unknown critical data limitation")
        ]
        active = relevant_context(original)
        for field in (
            "facts",
            "company_features",
            "bank_position",
            "hypotheses",
            "company_id",
            "news_id",
            "role",
            "event_type",
        ):
            assert getattr(active, field) == getattr(original, field)
        assert "unreviewed" in {g.id for g in active.gaps}
        assert {g.id for g in active.gaps} <= {g.id for g in original.gaps}
        assert len(active.gaps) < len(original.gaps)
        active.facts.clear()
        assert original.facts
    tampered = original.model_copy(deep=True)
    tampered.gaps.append(
        Gap(id="legacy_b1bb52455f60", explanation="Critical new evidence restriction")
    )
    assert tampered.gaps[-1] in relevant_context(tampered).gaps


def test_critic_pair_changes_only_instruction_and_never_bypasses_gate_for_publication():
    from .causal_research import PLAN, critic_probe, critic_request
    from .contracts import DraftV2, parse_context
    from .human_review import read

    cases = read(PLAN)["critic_cases"]
    case = next(c for c in cases if c["id"] == "H08")
    context = parse_context(case["context"])
    draft = DraftV2.model_validate_json(case["raw"])
    a, b = critic_request(context, draft, 7), critic_request(context, draft, 8)
    assert a["messages"][0]["content"] != b["messages"][0]["content"]
    a["messages"][0]["content"] = b["messages"][0]["content"]
    assert a == b
    probe = critic_probe(
        case, 8, lambda _: '{"findings":[],"decision":"accept_for_review"}'
    )
    assert probe["diagnostic_only"] and not probe["published"]
    assert "invalid_numeric_provenance" in {
        f["code"] for f in probe["deterministic_findings"]
    }
    with pytest.raises(ValueError):
        critic_request(context, draft, 9)


def test_missing_feature_blocks_references_but_id_only_swap_is_not_identity_validation():
    from .causal_research import PLAN
    from .contracts import DraftV2, parse_context
    from .engine import verify
    from .human_review import read

    case = next(c for c in read(PLAN)["critic_cases"] if c["id"] == "H24")
    context, draft = (
        parse_context(case["context"]),
        DraftV2.model_validate_json(case["raw"]),
    )
    assert not verify(context, draft)
    context.company_features = []
    assert "unknown_feature" in {f.code for f in verify(context, draft)}
    swapped = parse_context(case["context"])
    swapped.company_id = "another_company"
    assert not verify(swapped, draft)


@pytest.mark.parametrize("failure_at", (2, 3))
@pytest.mark.parametrize("failure_mode", ("unavailable", "reset"))
def test_budget_stop_replays_before_and_after_physical_attempt(
    tmp_path, monkeypatch, failure_at, failure_mode
):
    import sys

    import httpx

    from . import causal_research as research
    from .human_review import read
    from .live_smoke import smoke_client

    gets = [0]

    def handler(req):
        if req.method == "GET":
            gets[0] += 1
            if gets[0] == failure_at and failure_mode == "unavailable":
                return httpx.Response(503)
            return httpx.Response(
                200,
                json={
                    "info": {
                        "spend": 0,
                        "max_budget": 500,
                        "budget_reset_at": "new-reset"
                        if gets[0] == failure_at
                        else "fixed-reset",
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"findings":[],"decision":"accept_for_review"}'
                        }
                    }
                ]
            },
        )

    plan = tmp_path / "plan.json"
    case = read(research.PLAN)["critic_cases"][0]
    plan.write_text(json.dumps({"critic_cases": [case]}), encoding="utf-8")
    monkeypatch.setattr(research, "ROOT", tmp_path)
    monkeypatch.setattr(research, "api_key", lambda: "test")
    monkeypatch.setattr(
        research,
        "smoke_client",
        lambda: smoke_client(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["research", "critic", "--live", "--run-id", "failure", "--cases", str(plan)],
    )
    research.main()
    result = research.replay(tmp_path / "failure")
    assert result["outcomes"] == 1 and result["attempts"] == (failure_at == 3)


def test_active_gap_acknowledgments_do_not_require_hidden_ids():
    from .causal_research import MODEL, PLAN
    from .contracts import DraftV2, parse_context
    from .engine import request, verify
    from .evidence import relevant_context
    from .human_review import read

    case = next(c for c in read(PLAN)["critic_cases"] if c["id"] == "H24")
    full = parse_context(case["context"])
    active = relevant_context(full)
    draft = DraftV2.model_validate_json(case["raw"])
    draft.acknowledged_gap_ids = [g.id for g in active.gaps]
    draft.data_gaps = active.data_gaps
    assert not verify(active, draft)
    a, b = (
        request("analysis", full, model=MODEL),
        request("analysis", active, model=MODEL),
    )
    a["messages"][1]["content"] = b["messages"][1]["content"]
    assert a == b
