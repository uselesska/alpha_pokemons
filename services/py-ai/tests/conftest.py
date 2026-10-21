"""Общие фикстуры тестов py-ai."""

import json
from pathlib import Path

import pytest
from fakes.llm import FakeLLM

ROOT = Path(__file__).resolve().parents[3]
INSIGHT_FIXTURES = ROOT / "contracts" / "fixtures" / "insights"


@pytest.fixture
def fake_llm() -> FakeLLM:
    """Сценарный OpenAI-совместимый LLM: `fake_llm.reply(...)`, затем `fake_llm.client()` в код агента."""
    return FakeLLM()


@pytest.fixture
def insight_card() -> dict:
    """Эталонная карточка из contracts/fixtures — валидный «черновик агента»."""
    return json.loads((INSIGHT_FIXTURES / "U_9000001__key_rate.json").read_text(encoding="utf-8"))
