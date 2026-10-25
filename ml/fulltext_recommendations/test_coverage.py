"""Corpus diagnostics count observable hints and existing cache, never impact."""

import json

from ml.fulltext_recommendations.coverage import INDUSTRIES, TOPICS, labels, measure
from ml.fulltext_recommendations.test_preparation import news


def test_keyword_labels_do_not_confuse_shipments_or_verb_with_markets():
    assert "key_rate_credit" not in labels("Поставки товаров выросли", TOPICS)
    assert "key_rate_credit" in labels("Ставки по кредитам сохранены", TOPICS)
    assert "steel" not in labels("Компании стали работать лучше", INDUSTRIES)
    assert "steel" in labels("Цены на сталь выросли", INDUSTRIES)


def test_measure_separates_observed_rows_from_heuristic_hints(tmp_path):
    article = news(
        "Проект ещё не принят.\nОставайтесь на связи с РБК в «Максе».", "rbc"
    )
    article.title = "Предложили снизить налог"
    row = {"version_id": 42, "news": article.model_dump()}
    request = {
        "response_format": {"json_schema": {"name": "analysis"}},
        "messages": [{}, {"content": json.dumps({"context": {"news_id": article.id}})}],
    }
    (tmp_path / "paid.json").write_text(
        json.dumps({"request": request}), encoding="utf-8"
    )
    (tmp_path / "bad.json").write_text("{}", encoding="utf-8")
    result = measure([row], tmp_path)
    assert result["publications"] == 1
    assert result["sources"] == {"rbc": 1}
    assert result["headline_modality_hints"] == {"proposal_words": 1}
    assert result["topics"]["regulation_tax"] == 1
    assert result["preparation"]["changed_publications"] == 1
    assert result["preparation"]["selected_chars"] < result["preparation"]["raw_chars"]
    assert result["existing_cache"]["unique_news"] == 1
    assert result["existing_cache"]["malformed_files"] == ["bad.json"]
    assert "not validated" in result["label_method"]
