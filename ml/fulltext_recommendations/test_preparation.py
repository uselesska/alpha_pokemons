"""Service selection must never alter meaningful text or raw quote offsets."""

from copy import deepcopy

from ml.fulltext_recommendations.contracts import News
from ml.fulltext_recommendations.preparation import VERSION, prepare


def news(body, source="prime"):
    return News(
        schema_version="news-fulltext/1",
        id=source + "_123456abcdef",
        source_id=source,
        url="https://example.com/article",
        title="Test",
        body=body,
        published_at="2026-10-25T00:00:00Z",
        date_guessed=False,
        categories=[],
        text_origin="article",
    )


def test_registration_and_card_preserve_original_spans():
    notice = "Регистрация пройдена успешно!\r\nПожалуйста, перейдите по ссылке из письма, отправленного на\r\n"
    card = "ПРАЙМ\r\n1\r\n5\r\n4.7\r\n96\r\ninternet-group@rian.ru\r\n7 495 645-6601\r\nФГУП МИА «Россия сегодня»\r\nhttps://xn--c1acbl2abdlkab1og.xn--p1ai/awards/\r\n192\r\n40\r\n192\r\n40\r\n"
    caveat = "Если проект примут, правило вступит в силу. Это пока предложение.\r\n"
    article = news(notice + caveat + card + "Последнее существенное предложение.")
    before = deepcopy(article.model_dump())
    selected = prepare(article)
    assert article.model_dump() == before
    assert selected["version"] == VERSION
    assert len(selected["removed"]) == 2
    assert len(selected["spans"]) == 2
    assert caveat in selected["spans"][0]["text"]
    assert selected["spans"][-1]["text"].endswith("Последнее существенное предложение.")
    for span in selected["spans"]:
        assert article.body[span["start"] : span["end"]] == span["text"]
        quote = span["text"][:15]
        assert article.body[span["start"] : span["start"] + len(quote)] == quote
    assert prepare(article) == selected


def test_source_specific_and_narrow_registration_rule():
    body = "Регистрация пройдена успешно!\nКомпании зарегистрировали новые облигации."
    assert prepare(news(body))["spans"] == [
        {"start": 0, "end": len(body), "text": body}
    ]
    body = "ПРАЙМ\n1\n5\n4.7\n96\nЮридически значимая оговорка."
    assert not prepare(news(body))["removed"]


def test_rbc_promo_only_and_vedomosti_unchanged():
    caveat = "Проект ещё не принят. Санкции оспариваются.\n"
    promo = "Оставайтесь на связи с РБК в «Максе»."
    result = prepare(news(caveat + promo, "rbc"))
    assert result["spans"] == [{"start": 0, "end": len(caveat), "text": caveat}]
    assert not prepare(news(caveat + promo, "vedomosti_economics"))["removed"]


def test_empty_body_and_fingerprint_bind_raw_source():
    article = news("")
    first = prepare(article)
    assert first["spans"] == [{"start": 0, "end": 0, "text": ""}]
    article.body = "\r\n"
    second = prepare(article)
    assert first["source_fingerprint"] != second["source_fingerprint"]
    assert first["fingerprint"] != second["fingerprint"]
