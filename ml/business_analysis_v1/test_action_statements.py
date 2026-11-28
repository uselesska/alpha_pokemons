import pytest

from ml.business_analysis_v1.action_statements import action_statement
from ml.mvp_integration.rewrite_card_actions import rewrite


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Проверить график поставок?", "Проверить график поставок."),
        ("Есть ли в договоре индексация?", "Уточнить, есть ли в договоре индексация."),
        (
            "Если парк надо обновить, стоит ли запросить ставки?",
            "Если парк надо обновить, стоит запросить ставки.",
        ),
        (
            "Если ассортимент затронут — проверить сроки маркировки?",
            "Если ассортимент затронут — проверить сроки маркировки.",
        ),
        ("Клиент уже всё сделал?", None),
    ],
)
def test_statement_keeps_action_and_conditions(question, expected):
    assert action_statement(question)[0] == expected


def test_rewrite_keeps_sources_and_is_idempotent():
    old = {
        "text": "Оценить запасы?",
        "action_type": "question",
        "kind": "ai_inference",
        "source_ids": ["news:test"],
        "feature_refs": ["test"],
        "citations": [{"source_id": "news:test", "quote": "Факт"}],
    }
    updated, _, _ = rewrite([old])
    assert updated == [{**old, "text": "Оценить запасы.", "action_type": "step"}]
    assert rewrite(updated)[0] == updated
