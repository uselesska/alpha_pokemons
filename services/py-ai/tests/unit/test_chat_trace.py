"""Трасса вопроса по карточке (storage/traces.py): шаги, план, исход и токены по шагам из потока агента."""

import asyncio

from fakes.llm import FakeLLM

from radar_ai.agent.chat import ChatAgent, ChatRequest
from radar_ai.llm.client import LLMClient
from radar_ai.storage.traces import ChatTrace

PLAN = {"plan": "Проверю выводы карточки.", "tools": ["get_card_analysis"]}


def traced_run(fake: FakeLLM, card: dict) -> tuple[list[dict], ChatTrace]:
    async def go():
        llm = LLMClient(fake.async_client(), {"chat": "qwen-chat", "plan": "gemma-plan"})
        trace = ChatTrace(
            request_id="req_1",
            user_id="usr_1",
            company_id=card["company_id"],
            role=card["role"],
            insight_id=card["id"],
            usage=lambda: llm.usage,
            models={"plan": llm.model("plan"), "llm": llm.model("chat"), "revise": llm.model("chat")},
        )
        req = ChatRequest(
            request_id="req_1",
            user_id="usr_1",
            company_id=card["company_id"],
            role=card["role"],
            insight_id=card["id"],
            question="Что это значит для наших кредитов?",
            insight=card,
            profile=None,
            budget={"max_tokens": None},
        )
        events = []
        async for event in ChatAgent(llm, max_critic_iterations=1).run(req):
            trace.observe(event)
            events.append(event)
        return events, trace

    return asyncio.run(go())


def test_trace_collects_finished_steps_with_tokens(fake_llm, insight_card):
    claim = {"kind": "ai_inference", "text": "Долг дорожает.", "source_ids": [], "feature_refs": []}
    fake_llm.reply(json_body=PLAN)
    fake_llm.reply(json_body={"outcome": "answered", "claims": [claim], "data_gaps": []})
    events, trace = traced_run(fake_llm, insight_card)

    finished = [e for e in events if e["type"] == "step" and e["status"] != "running"]
    assert [s["seq"] for s in trace.steps] == [s["seq"] for s in finished]
    assert [s["name"] for s in trace.steps] == ["plan", "get_card_analysis", "draft_answer", "critic", "final"]
    assert trace.plan == [finished[0]["summary"]]
    assert trace.outcome == "relevant" and trace.error is None
    # Токены разложены по шагам с вызовом модели и в сумме равны расходу прогона.
    by_name = {s["name"]: s for s in trace.steps}
    assert by_name["plan"]["model"] == "gemma-plan" and by_name["draft_answer"]["model"] == "qwen-chat"
    assert by_name["plan"]["prompt_tokens"] > 0 and by_name["draft_answer"]["prompt_tokens"] > 0
    assert by_name["critic"]["prompt_tokens"] == 0 and by_name["critic"]["model"] is None
    assert sum(s["prompt_tokens"] for s in trace.steps) == fake_llm.prompt_tokens
    assert sum(s["completion_tokens"] for s in trace.steps) == fake_llm.completion_tokens


def test_trace_keeps_failed_step_and_error_code(fake_llm, insight_card):
    fake_llm.reply(json_body=PLAN)
    fake_llm.fail(500)
    _, trace = traced_run(fake_llm, insight_card)

    assert trace.error == "ai_unavailable" and trace.outcome is None
    assert trace.steps[-1]["name"] == "draft_answer" and trace.steps[-1]["status"] == "error"
