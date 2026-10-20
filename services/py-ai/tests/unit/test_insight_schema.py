"""Контракт карточки инсайта: модели ↔ contracts/schemas/insight.schema.json ↔ фикстуры contracts/fixtures."""

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from radar_ai.schemas import Insight, export

ROOT = Path(__file__).resolve().parents[4]
FIXTURES = sorted((ROOT / "contracts" / "fixtures" / "insights").glob("*.json"))


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def card() -> dict:
    return load(ROOT / "contracts" / "fixtures" / "insights" / "U_9000001__key_rate.json")


def test_committed_schema_matches_models():
    for name, model in export.SCHEMAS.items():
        committed = (ROOT / "contracts" / "schemas" / name).read_text(encoding="utf-8")
        assert committed == export.render(model), f"{name} устарел: python -m radar_ai.schemas.export"


def test_fixtures_exist():
    assert len(FIXTURES) >= 3


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.name)
def test_fixture_is_valid_and_canonical(path: Path):
    raw = load(path)
    insight = Insight.model_validate(raw)
    # Фикстура должна совпадать с тем, что сериализует сервис: все поля на месте, лишних нет.
    assert insight.model_dump(mode="json") == raw


def test_fixture_ids_unique():
    ids = [load(p)["id"] for p in FIXTURES]
    assert len(ids) == len(set(ids))


def test_fact_requires_source(card):
    card["event"]["facts"][0]["source_ids"] = []
    with pytest.raises(ValidationError, match="source_ids"):
        Insight.model_validate(card)


def test_claim_fact_requires_source(card):
    claim = card["why_it_matters"][1]
    assert claim["kind"] == "fact"
    claim["source_ids"] = []
    with pytest.raises(ValidationError, match="факт должен ссылаться"):
        Insight.model_validate(card)


def test_alfa_view_requires_bank_source(card):
    card["why_it_matters"][0]["kind"] = "alfa_view"  # источники — новость и профиль, материала банка нет
    with pytest.raises(ValidationError, match="материал Альфа-Банка"):
        Insight.model_validate(card)


def test_bank_view_accepts_only_alfa_view(card):
    card["bank_view"][0]["kind"] = "ai_inference"
    with pytest.raises(ValidationError, match="alfa_view"):
        Insight.model_validate(card)


def test_dangling_source_id(card):
    card["risks"][0]["source_ids"].append("news:unknown")
    with pytest.raises(ValidationError, match="news:unknown"):
        Insight.model_validate(card)


def test_dangling_feature_ref(card):
    card["actions"][0]["feature_refs"] = ["CL_PRODUCT_DEP_MARK"]
    with pytest.raises(ValidationError, match="CL_PRODUCT_DEP_MARK"):
        Insight.model_validate(card)


def test_source_type_matches_prefix(card):
    card["sources"][0]["type"] = "alfa"
    with pytest.raises(ValidationError, match="префиксом"):
        Insight.model_validate(card)


def test_duplicate_sources(card):
    card["sources"].append(copy.deepcopy(card["sources"][0]))
    with pytest.raises(ValidationError, match="повторяются"):
        Insight.model_validate(card)


@pytest.mark.parametrize(
    "source_id",
    ["alfa:key_rate_0911", "alfa:Key_Rate#p1", "news:", "profile:", "web:812", "news:8 12"],
)
def test_bad_source_id_format(card, source_id):
    card["why_it_matters"][0]["source_ids"] = [source_id]
    with pytest.raises(ValidationError):
        Insight.model_validate(card)


def test_extra_fields_forbidden(card):
    card["impact"]["color"] = "red"
    with pytest.raises(ValidationError, match="color"):
        Insight.model_validate(card)


def test_scores_bounded(card):
    card["impact"]["score"] = 1.2
    with pytest.raises(ValidationError):
        Insight.model_validate(card)
