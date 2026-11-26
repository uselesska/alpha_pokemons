import json

from ml.eval.gold_benchmark_v02.real_news.shared_cards import event_card, role_cards


def test_rejected_role_stops_and_only_the_explicit_revision_returns():
    ref = "profile:company:test"
    shared = {
        "id": "public",
        "event_id": "event",
        "source": {"facts": []},
        "headline": "Общий заголовок",
    }
    decision = {
        "result": {
            "event_id": "event",
            "company_id": "company",
            "decision": "supported_conditional",
            "company_feature_refs": [ref],
            "unsupported_premises": [],
            "realization_conditions": ["При наличии договора"],
            "missing_evidence": [],
        }
    }
    trace = {"context": {"company_features": [{"id": ref, "value": "test"}]}}
    draft = {
        "relevance": "Проверка применима при наличии договора.",
        "action": "Уточнить наличие договора.",
        "company_refs": [ref],
    }
    calls = []

    def complete(stage, scope, request):
        evidence = json.loads(request["messages"][1]["content"])
        attempt = scope[-1]
        calls.append((stage, attempt, set(evidence["roles"])))
        if stage == "role_analyst":
            if attempt == 1:
                assert evidence["revision"]["cfo"]["feedback"] == "Уточни срок"
            return json.dumps(
                {
                    "roles": {
                        role: draft for role in evidence["roles"] if role != "treasurer"
                    }
                }
            )
        if attempt == 1:
            return json.dumps(
                {
                    "roles": {
                        "cfo": {
                            "status": "revise",
                            "reason": "wording",
                            "feedback": "Сократи",
                        }
                    }
                }
            )
        return json.dumps(
            {
                "roles": {
                    "owner": {"status": "reject", "reason": "unsupported"},
                    "ceo": {"status": "approve", "reason": "ok"},
                    "cfo": {
                        "status": "revise",
                        "reason": "wording",
                        "feedback": "Уточни срок",
                    },
                    "chief_accountant": {
                        "status": "revise",
                        "reason": "unsupported",
                        "feedback": "Уточни",
                    },
                }
            }
        )

    roles = ["owner", "ceo", "cfo", "chief_accountant", "treasurer"]
    output = role_cards(
        shared,
        (decision, trace, []),
        roles,
        complete,
        historical=False,
        progress=lambda *_: None,
    )
    assert [(stage, attempt) for stage, attempt, _ in calls] == [
        ("role_analyst", 0),
        ("role_critic", 0),
        ("role_analyst", 1),
        ("role_critic", 1),
    ]
    assert calls[-2][2] == calls[-1][2] == {"cfo"}
    assert output["owner"] == {
        "status": "critic_reject",
        "reason": "unsupported",
        "revised": False,
    }
    assert output["chief_accountant"]["reason"] == "invalid_or_unfixable_verdict"
    assert output["treasurer"]["status"] == "gate_reject"
    assert output["cfo"]["status"] == "critic_reject" and output["cfo"]["revised"]
    assert output["ceo"]["card"]["shared_card_id"] == shared["id"]
    assert output["ceo"]["card"]["relation"] == "supported_conditional"


def test_shared_card_rejects_bad_evidence_before_the_critic():
    calls = []

    def complete(stage, scope, request):
        calls.append(stage)
        return (
            '{"headline":"Заголовок","summary":"Резюме","evidence_refs":["unrelated"]}'
        )

    result = event_card(
        {
            "event_id": "event",
            "news_id": "news",
            "source_ref": "news:news",
            "facts": [{"quote": "Факт"}],
            "assertion_status": "announced",
            "temporal_status": "unknown",
            "subject": "Событие",
        },
        complete,
    )
    assert result["status"] == "gate_reject"
    assert calls == ["shared_analyst"]
