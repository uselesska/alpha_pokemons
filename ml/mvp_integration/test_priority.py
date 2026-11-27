"""Legacy text shortlist order: an industry title is strongest, macro news is flagged."""

from types import SimpleNamespace

from ml.mvp_integration.background import priority

BORROWER_IMPORTER = {
    "raw": {"FTS_FLAG": "1.0", "CL_PRODUCT_LOA_MARK": "1.0"},
}
DOMESTIC = {"raw": {"FTS_FLAG": "0.0", "CL_PRODUCT_LOA_MARK": "1.0"}}


def rank(profile, title, reasons):
    return priority(profile, SimpleNamespace(title=title), reasons)


def test_key_rate_outranks_industry_word_in_body():
    rate = rank(
        BORROWER_IMPORTER,
        "Когда ЦБ продолжит цикл снижения ставки",
        ["financing_research"],
    )
    war_report = rank(
        BORROWER_IMPORTER,
        "Минобороны сообщило о более 300 обезвреженных у Алешек мин",
        ["subject_activity:food"],
    )
    assert rate > war_report


def test_industry_in_title_is_strongest():
    assert rank(
        DOMESTIC, "Цены на пищевые продукты выросли", ["subject_activity:food"]
    ) > rank(
        DOMESTIC, "Когда ЦБ продолжит цикл снижения ставки", ["financing_research"]
    )


def test_salary_word_alone_is_not_a_labour_market_signal():
    alimony = rank(
        BORROWER_IMPORTER,
        "Назван способ взыскать алименты с получающего «серую» зарплату родителя",
        ["employer_research"],
    )
    labour = rank(
        BORROWER_IMPORTER,
        "Дефицит кадров на рынке труда усилился",
        ["employer_research"],
    )
    assert alimony == 0 < labour


def test_currency_title_gets_no_macro_boost():
    title = "В России спрогнозировали курс доллара к концу 2026 года"
    assert rank(BORROWER_IMPORTER, title, ["financing_research"]) == 0
    assert rank(BORROWER_IMPORTER, "На культуру выделят 782,5 млрд рублей", []) == 0


def test_macro_title_never_outranks_industry_title():
    assert rank(
        BORROWER_IMPORTER,
        "Банк России сохранил ключевую ставку, кредит дорожает",
        ["financing_research", "employer_research"],
    ) < rank(
        BORROWER_IMPORTER, "Цены на пищевые продукты выросли", ["subject_activity:food"]
    )


def test_macro_only_shortlist_is_flagged():
    from ml.mvp_integration.background import is_macro

    assert is_macro(["financing_research", "employer_research"])
    assert not is_macro(["financing_research", "subject_activity:food"])
    assert not is_macro([])
