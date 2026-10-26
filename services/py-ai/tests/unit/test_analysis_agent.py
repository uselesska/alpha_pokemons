"""Проверка новости (agent/analysis.py) на сценарном LLM: значимость, сборка карточки, критик, починка ссылок."""

import asyncio
import json
from pathlib import Path

import pytest
from fakes.llm import FakeLLM

from radar_ai.agent.analysis import AnalysisAgent, CardDraft, InsightRequest, company_features, news_source
from radar_ai.llm.client import LLMClient, LLMError
from radar_ai.research.search import ResearchHit
from radar_ai.schemas.insight import Insight

# Не через conftest: при полном прогоне имя conftest занимает tests/integration/conftest.py.
ROOT = Path(__file__).resolve().parents[4]
PROFILE = json.loads((ROOT / "contracts" / "fixtures" / "companies" / "U_9000001.json").read_text(encoding="utf-8"))
NEWS = {
    "title": "ЦБ повысил ключевую ставку до 16%",
    "text": "Совет директоров Банка России повысил ставку на 200 б.п.",
}
RELEVANT = {
    "outcome": "relevant",
    "explanation": "У компании кредиты и лизинг, а строители-покупатели чувствительны к ставке.",
    "event_title": "Банк России повысил ключевую ставку до 16%",
    "event_type": "key_rate",
    "matched_refs": ["CL_PRODUCT_LOA_MARK", "counterparty_okved:41", "NOT_A_FEATURE"],
    "direction": "risk",
    "level": "high",
    "impact_score": 0.9,
    "relevance_score": 0.85,
}


def card(**overrides):
    base = {
        "headline": "Ставка 16%: кредиты подорожают, строители-покупатели будут тянуть с оплатой",
        "facts": [{"kind": "fact", "text": "ЦБ повысил ставку до 16%.", "source_ids": ["NEWS"], "feature_refs": []}],
        "why_it_matters": [
            {
                "kind": "ai_inference",
                "text": "Кредиты компании подорожают.",
                "source_ids": ["NEWS", "profile:CL_PRODUCT_LOA_MARK"],
                "feature_refs": ["CL_PRODUCT_LOA_MARK"],
            }
        ],
        "risks": [
            {
                "kind": "ai_inference",
                "text": "Строители затянут оплату.",
                "source_ids": ["graph:buyers_okved:41"],
                "feature_refs": ["counterparty_okved:41"],
                "level": "high",
                "horizon": "short",
            }
        ],
        "opportunities": [],
        "actions": [
            {
                "kind": "ai_inference",
                "text": "Пересмотреть лимиты отсрочки.",
                "source_ids": ["graph:buyers_okved:41"],
                "feature_refs": [],
                "action_type": "step",
                "bank_product": "factoring",
            }
        ],
        "bank_view": [],
        "confidence": "medium",
        "data_gaps": ["Нет доли кредитов с плавающей ставкой."],
    }
    base.update(overrides)
    return base


def request(**news) -> InsightRequest:
    return InsightRequest(
        request_id="an_TEST1",
        user_id="usr_demo_admin",
        company_id="U_9000001",
        role="cfo",
        profile=PROFILE,
        news={**NEWS, **news},
    )


def run(fake: FakeLLM, req: InsightRequest, search=None) -> dict:
    async def go():
        agent = AnalysisAgent(LLMClient(fake.async_client(), {"chat": "deepseek", "plan": "gemma"}), search=search)
        return await agent.run(req)

    return asyncio.run(go())


def test_features_from_profile_use_fixture_codes():
    refs = {f.ref: f.source["id"] for f in company_features(PROFILE)}
    assert refs["CL_PRODUCT_LOA_MARK"] == "profile:CL_PRODUCT_LOA_MARK"
    assert refs["counterparty_okved:41"] == "graph:buyers_okved:41"
    assert "FACTORING_MARK" not in refs, "факторинга у компании нет — это не признак"
    assert any(r == "FTS_COUNTRY_NAME" for r in refs)


def test_relevant_news_becomes_valid_card(fake_llm):
    # id новости детерминирован (хэш ссылки и заголовка) — подставляем его в ответ модели.
    nid = news_source(request(), "2026-10-25T00:00:00Z")["id"]
    fake_llm.reply(json_body=RELEVANT)
    fake_llm.reply(when="<sources>", json_body=json.loads(json.dumps(card()).replace('"NEWS"', f'"{nid}"')))

    result = run(fake_llm, request())
    fake_llm.assert_all_used()
    assert result["outcome"] == "relevant"
    insight = Insight.model_validate(result["insight"])
    assert insight.id == "ins_an_TEST1" and insight.trace_id == "tr_an_TEST1"
    assert insight.company_id == "U_9000001" and insight.role.value == "cfo"
    assert [f.ref for f in insight.relevance.matched_features] == ["CL_PRODUCT_LOA_MARK", "counterparty_okved:41"]
    assert {s.id for s in insight.sources} == {nid, "profile:CL_PRODUCT_LOA_MARK", "graph:buyers_okved:41"}
    assert insight.event.event_type == "key_rate" and insight.impact.direction.value == "risk"
    assert insight.actions[0].bank_product == "factoring"
    # Текст новости — данные в размеченном блоке, а не инструкция.
    assert "<news><title>ЦБ повысил ключевую ставку до 16%</title>" in fake_llm.calls[0].prompt


@pytest.mark.parametrize("outcome", ["not_relevant", "insufficient_data"])
def test_not_relevant_news_has_no_card(fake_llm, outcome):
    fake_llm.reply(json_body={**RELEVANT, "outcome": outcome, "matched_refs": []})
    result = run(fake_llm, request())
    assert result == {"outcome": outcome, "explanation": RELEVANT["explanation"], "insight": None}
    assert len(fake_llm.calls) == 1, "черновик карточки не строится"


def test_relevant_without_real_features_is_not_relevant(fake_llm):
    fake_llm.reply(json_body={**RELEVANT, "matched_refs": ["MADE_UP"]})
    result = run(fake_llm, request())
    assert result["outcome"] == "not_relevant" and result["insight"] is None


def test_critic_then_repair_fixes_invented_references(fake_llm):
    bad = card(
        facts=[{"kind": "fact", "text": "Инфляция 9%.", "source_ids": ["news:made_up"], "feature_refs": []}],
        bank_view=[{"kind": "alfa_view", "text": "Банк ждёт 15%.", "source_ids": [], "feature_refs": []}],
    )
    bad["why_it_matters"][0]["feature_refs"] = ["NOPE"]
    bad["why_it_matters"][0]["source_ids"] = ["profile:CL_PRODUCT_LOA_MARK"]
    fake_llm.reply(json_body=RELEVANT)
    fake_llm.reply(json_body=bad, times=2)  # черновик и доработка — модель так и не исправилась
    result = run(fake_llm, request())
    fake_llm.assert_all_used()
    assert "Исправь карточку по замечаниям" in fake_llm.calls[2].prompt
    insight = Insight.model_validate(result["insight"])
    assert insight.event.facts[0].source_ids[0].startswith("news:checked_"), "факт без опоры ссылается на новость"
    assert insight.bank_view == [], "позиция банка без материала банка — не позиция банка"
    assert (
        insight.why_it_matters[-1].text == "Банк ждёт 15%." and insight.why_it_matters[-1].kind.value == "ai_inference"
    )
    assert insight.why_it_matters[0].feature_refs == []


def test_research_hits_become_bank_sources(fake_llm):
    hit = ResearchHit("alfa:key_rate_0911#p2", "Ключевая ставка ЦБ РФ", "2026-09-11", False, "Ставка до конца года.")

    async def search(text, exclude):
        return [hit]

    fake_llm.reply(json_body=RELEVANT)
    fake_llm.reply(
        json_body=card(
            facts=[{"kind": "fact", "text": "ЦБ повысил ставку.", "source_ids": [], "feature_refs": []}],
            bank_view=[
                {
                    "kind": "alfa_view",
                    "text": "Банк ждёт ставку выше.",
                    "source_ids": [hit.source_id],
                    "feature_refs": [],
                }
            ],
        ),
        times=2,
    )
    insight = Insight.model_validate(run(fake_llm, request(), search=search)["insight"])
    assert insight.bank_view[0].source_ids == [hit.source_id]
    assert any(s.id == hit.source_id and s.type.value == "alfa" for s in insight.sources)


def test_link_is_kept_as_news_url():
    src = news_source(request(link="https://www.cbr.ru/press/pr/?file=16.htm"), "2026-10-25T00:00:00Z")
    assert src["url"] == "https://www.cbr.ru/press/pr/?file=16.htm" and src["publisher"] == "www.cbr.ru"


def test_llm_failure_propagates_for_503(fake_llm, monkeypatch):
    monkeypatch.setattr("radar_ai.llm.client.RETRY_PAUSES", (0, 0))
    fake_llm.fail(503, times=3)
    with pytest.raises(LLMError) as e:
        run(fake_llm, request())
    assert e.value.code == "ai_unavailable"


def test_card_schema_requires_all_blocks_for_model():
    assert set(CardDraft.model_json_schema()["required"]) == {
        "headline", "facts", "why_it_matters", "risks", "opportunities", "actions", "bank_view", "confidence", "data_gaps",
    }  # fmt: skip
