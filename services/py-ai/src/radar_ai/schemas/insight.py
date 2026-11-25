"""Карточка инсайта: контракт между агентом (py-ai), go-api и фронтом.

Источник правды — модели этого модуля. `contracts/schemas/insight.schema.json` генерируется из них
командой `python -m radar_ai.schemas.export`; тест сверяет файл с моделями, поэтому руками его не правим.

Каждое утверждение — `Claim` с меткой `kind` (факт / позиция Альфа-Банка / вывод AI) и ссылками на источники
(`source_ids`) и признаки компании (`feature_refs`). Все ссылки обязаны разрешаться внутри карточки: источники —
в `sources`, признаки — в `relevance.matched_features`. Так по одной карточке видно, на чём основан каждый вывод.
"""

from collections.abc import Iterator
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

SCHEMA_VERSION = "1.0"

# Регулярки пишем так, чтобы они одинаково работали в Python и в ECMA-262 (JSON Schema у фронта и Go):
# без \w и \d, у которых в этих движках разный смысл.
SOURCE_ID_PATTERN = r"^(news:[A-Za-z0-9._-]+|alfa:[a-z0-9_]+#p[0-9]+|profile:[A-Za-z0-9_.:-]+|graph:\S+)$"
FEATURE_REF_PATTERN = r"^[A-Za-z][A-Za-z0-9_]*(:\S+( \S+)*)?$"
COMPANY_ID_PATTERN = r"^U_[0-9]+$"
INSIGHT_ID_PATTERN = r"^ins_[A-Za-z0-9_-]+$"
TRACE_ID_PATTERN = r"^tr_[A-Za-z0-9_-]+$"
SLUG_PATTERN = r"^[a-z][a-z0-9_]*$"
URL_PATTERN = r"^https?://\S+$"

SourceId = Annotated[str, StringConstraints(pattern=SOURCE_ID_PATTERN)]
FeatureRef = Annotated[str, StringConstraints(pattern=FEATURE_REF_PATTERN)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Score = Annotated[float, Field(ge=0, le=1)]

SOURCE_PREFIX = {"news": "news:", "alfa": "alfa:", "profile": "profile:", "graph": "graph:"}


class ClaimKind(StrEnum):
    """Происхождение утверждения: фронт рисует по нему метку «Факт», «Позиция Альфа-Банка» или «Вывод AI»."""

    FACT = "fact"
    ALFA_VIEW = "alfa_view"
    AI_INFERENCE = "ai_inference"


class Role(StrEnum):
    """Роль пользователя: одна компания — несколько пользователей с разными ролями."""

    OWNER = "owner"
    CEO = "ceo"
    CFO = "cfo"
    CHIEF_ACCOUNTANT = "chief_accountant"
    TREASURER = "treasurer"


class Level(StrEnum):
    """Качественная оценка; unknown означает отсутствие расчёта, а не низкий уровень."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    UNKNOWN = "unknown"


class ImpactDirection(StrEnum):
    """Знак влияния события на компанию — бейдж «риск / возможность» в карточке."""

    RISK = "risk"
    OPPORTUNITY = "opportunity"
    MIXED = "mixed"
    NEUTRAL = "neutral"


class Horizon(StrEnum):
    """Горизонт последствия: short — до 3 месяцев, medium — 3–12 месяцев, long — больше года."""

    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"


class ActionType(StrEnum):
    """step — конкретное действие, question — вопрос для дополнительного анализа, scenario — сценарий развития."""

    STEP = "step"
    QUESTION = "question"
    SCENARIO = "scenario"


class SourceType(StrEnum):
    """Тип источника; совпадает с префиксом его id."""

    NEWS = "news"
    ALFA = "alfa"
    PROFILE = "profile"
    GRAPH = "graph"


class _Model(BaseModel):
    # extra=forbid ловит опечатки в фикстурах и лишние поля в ответе LLM; поля с дефолтами в схеме
    # всё равно обязательные — в сериализованном JSON они есть всегда, фронту не нужно проверять undefined.
    model_config = ConfigDict(
        extra="forbid",
        use_attribute_docstrings=True,
        json_schema_serialization_defaults_required=True,
    )


def _grounding_rules(schema: dict[str, Any]) -> None:
    """Те же правила, что в `_ClaimBase._check_grounding`, — для валидаторов JSON Schema на стороне Go и фронта."""
    schema["allOf"] = [
        {
            "if": {"properties": {"kind": {"const": ClaimKind.FACT.value}}, "required": ["kind"]},
            "then": {"properties": {"source_ids": {"minItems": 1}}},
        },
        {
            "if": {"properties": {"kind": {"const": ClaimKind.ALFA_VIEW.value}}, "required": ["kind"]},
            "then": {"properties": {"source_ids": {"contains": {"pattern": "^alfa:"}}}},
        },
    ]


class Citation(_Model):
    source_id: SourceId
    """Идентификатор из source_ids этого утверждения."""
    quote: Annotated[str, StringConstraints(min_length=1)]
    """Дословный фрагмент, на который опирается это утверждение."""


class _ClaimBase(_Model):
    kind: ClaimKind
    """fact — подтверждено источником; alfa_view — позиция или аналитика Альфа-Банка; ai_inference — вывод модели."""
    text: Text
    """Само утверждение: одно-два предложения на русском."""
    source_ids: list[SourceId] = Field(default_factory=list)
    """Источники из `Insight.sources`: `news:<id>`, `alfa:<doc_id>#p<страница>`, `profile:<поле>`, `graph:<связь>`."""
    citations: list[Citation] = Field(default_factory=list, exclude_if=lambda value: not value)
    """Проверенные цитаты конкретного утверждения, если они сохранены."""
    feature_refs: list[FeatureRef] = Field(default_factory=list)
    """Признаки компании из `relevance.matched_features`, на которые опирается утверждение."""

    @model_validator(mode="after")
    def _check_grounding(self) -> Self:
        if any(citation.source_id not in self.source_ids for citation in self.citations):
            raise ValueError("цитата должна ссылаться на источник утверждения")
        if self.kind is ClaimKind.FACT and not self.source_ids:
            raise ValueError("факт должен ссылаться хотя бы на один источник")
        if self.kind is ClaimKind.ALFA_VIEW and not any(s.startswith("alfa:") for s in self.source_ids):
            raise ValueError("позиция банка должна ссылаться на материал Альфа-Банка (source_id вида alfa:...)")
        return self


class Claim(_ClaimBase):
    """Утверждение карточки с меткой происхождения и ссылками на источники и признаки."""

    model_config = ConfigDict(json_schema_extra=_grounding_rules)


class Fact(_ClaimBase):
    """Подтверждённый факт события — блок «Что произошло»."""

    kind: Literal[ClaimKind.FACT] = ClaimKind.FACT
    source_ids: list[SourceId] = Field(min_length=1)
    """Источники факта; хотя бы один обязателен."""


class BankView(_ClaimBase):
    """Позиция Альфа-Банка — блок «Как это оценивает банк»."""

    kind: Literal[ClaimKind.ALFA_VIEW] = ClaimKind.ALFA_VIEW
    source_ids: list[SourceId] = Field(min_length=1, json_schema_extra={"contains": {"pattern": "^alfa:"}})
    """Источники позиции; среди них хотя бы один материал банка (`alfa:...`)."""


class Consequence(Claim):
    """Риск или возможность для компании."""

    level: Level
    """Насколько это значимо для компании."""
    horizon: Horizon | None = None
    """Когда проявится; null — горизонт неясен."""


class Action(Claim):
    """Возможное действие, вопрос для анализа или сценарий развития ситуации."""

    action_type: ActionType
    bank_product: Annotated[str, StringConstraints(pattern=SLUG_PATTERN)] | None = None
    """Продукт банка для нативной кнопки рядом с действием (например, `credit_refinancing`); null — без кнопки."""


class MatchedFeature(_Model):
    """Признак компании, из-за которого карточка попала в ленту, — строка «Почему вы это видите»."""

    ref: FeatureRef
    """Код признака: поле профиля (`CL_PRODUCT_LOA_MARK`) или поле со значением (`counterparty_okved:41`)."""
    label: Text
    """Человекочитаемое описание для интерфейса: «Кредиты в Альфа-Банке»."""
    weight: Score | None = None
    """Вклад признака в релевантность, 0–1; null — не считали."""


class ScoreFactor(_Model):
    code: Text
    label: Text
    points: int = Field(ge=0, le=100)
    max_points: int = Field(ge=1, le=100)


class RelevanceAssessment(_Model):
    """Versioned rule-based index, never a calibrated probability."""

    version: Literal["evidence-relevance/1"]
    kind: Literal["rules_index"]
    decision: Literal["direct", "supported_conditional"]
    factors: list[ScoreFactor] = Field(min_length=1)
    limitation: Text
    impact_status: Literal["not_assessed"]
    confidence_basis: Text

    @model_validator(mode="after")
    def valid_total(self) -> Self:
        if sum(f.max_points for f in self.factors) != 100:
            raise ValueError("factor maxima must sum to 100")
        if any(f.points > f.max_points for f in self.factors):
            raise ValueError("factor exceeds its maximum")
        return self


class Relevance(_Model):
    """Почему событие важно именно этой компании."""

    score: Score
    """Релевантность события профилю компании, 0–1."""
    matched_features: list[MatchedFeature]
    explanation: Text | None = None
    """Готовая фраза «Почему вы это видите»; null — фронт собирает её из matched_features."""
    assessment: RelevanceAssessment | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def assessed_score(self) -> Self:
        if (
            self.assessment is not None
            and abs(self.score * 100 - sum(f.points for f in self.assessment.factors)) > 1e-6
        ):
            raise ValueError("score does not match versioned assessment")
        return self


class Impact(_Model):
    """Бейдж влияния в карточке и ключ сортировки ленты."""

    direction: ImpactDirection
    level: Level
    score: Score
    """Сила влияния с учётом роли, 0–1; лента сортируется по убыванию."""


class Event(_Model):
    """Блок «Что произошло»: событие и его подтверждённые факты."""

    title: Text
    """Заголовок события (не вывод — вывод в `Insight.headline`)."""
    event_type: Annotated[str, StringConstraints(pattern=SLUG_PATTERN)]
    """Тип события из разметки новости: key_rate, labour_market, consumer_demand, commodity_prices и т. д."""
    published_at: datetime
    """Время публикации первой новости о событии, UTC."""
    facts: list[Fact] = Field(min_length=1)


class BankDocument(_Model):
    id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]+$")]
    date: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}(-[0-9]{2})?$")]
    """Дата публикации с точностью до дня или месяца, как в каталоге."""
    page: int = Field(ge=1)


class Source(_Model):
    """Источник, на который ссылаются утверждения карточки: новость, материал банка, признак профиля, связь в графе."""

    id: SourceId
    type: SourceType
    title: Text
    """Заголовок новости, название материала банка или подпись признака."""
    publisher: Text | None = None
    """Издание или автор материала."""
    url: Annotated[str, StringConstraints(pattern=URL_PATTERN)] | None = None
    """Ссылка на первоисточник; null — ссылки нет (например, PDF банка, который нельзя распространять)."""
    published_at: datetime | None = None
    bank_document: BankDocument | None = Field(default=None, exclude_if=lambda value: value is None)
    """Документ и страница материала Альфа-Банка, если есть сведения о публикации."""
    excerpt: Text | None = None
    """Фрагмент источника, подтверждающий утверждения."""
    stale: bool = False
    """Материал устарел: показываем, но не выдаём за текущую позицию банка."""

    @model_validator(mode="after")
    def _check_prefix(self) -> Self:
        if not self.id.startswith(SOURCE_PREFIX[self.type]):
            raise ValueError(f"источник {self.id}: тип {self.type} не совпадает с префиксом id")
        if self.bank_document and self.id != f"alfa:{self.bank_document.id}#p{self.bank_document.page}":
            raise ValueError("документ и страница должны совпадать с идентификатором источника")
        return self


class RankingComponents(_Model):
    company_match: int = Field(ge=0, le=36)
    modality: int = Field(ge=0, le=16)
    source: int = Field(ge=0, le=4)
    company_evidence: int = Field(ge=0, le=9)
    role_action: int = Field(ge=0, le=4)


class Ranking(_Model):
    """Базовый приоритет чтения. Бонус свежести применяется при выдаче."""

    version: Literal["reading-order/2"]
    score: int
    components: RankingComponents

    @model_validator(mode="after")
    def _check_total(self) -> Self:
        if self.score != sum(self.components.model_dump().values()):
            raise ValueError("ranking score does not match its components")
        return self


class Insight(_Model):
    """Карточка инсайта для пары «событие × компания × роль»: отвечает на 6 вопросов кейса."""

    schema_version: Literal["1.0"] = SCHEMA_VERSION
    """Версия контракта; несовместимое изменение — новая версия."""
    id: Annotated[str, StringConstraints(pattern=INSIGHT_ID_PATTERN)]
    company_id: Annotated[str, StringConstraints(pattern=COMPANY_ID_PATTERN)]
    """SYNTHETIC_U компании из данных кейса."""
    role: Role
    """Роль, под которую написана интерпретация."""
    created_at: datetime
    """Когда агент собрал карточку, UTC."""
    headline: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    """Заголовок-вывод карточки: что событие значит для компании."""
    impact: Impact
    event: Event
    relevance: Relevance
    ranking: Ranking | None = Field(default=None, exclude_if=lambda value: value is None)
    why_it_matters: list[Claim] = Field(min_length=1)
    """«Почему это важно для этой компании?»"""
    risks: list[Consequence] = Field(default_factory=list)
    opportunities: list[Consequence] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    """«Какие действия могут быть релевантны?»"""
    bank_view: list[BankView] = Field(default_factory=list)
    """«Как это оценивает банк?» Пусто — у банка нет материала по теме, причина в data_gaps."""
    sources: list[Source] = Field(min_length=1)
    """Все источники, на которые ссылаются утверждения, — «На чём основан вывод?»"""
    confidence: Level
    """Уверенность агента в выводах карточки."""
    data_gaps: list[Text] = Field(default_factory=list)
    """Чего не хватило для вывода: честное «недостаточно данных» с указанием, каких именно."""
    trace_id: Annotated[str, StringConstraints(pattern=TRACE_ID_PATTERN)]
    """Трасса агента, по которой восстанавливается, как получен вывод."""

    def claims(self) -> Iterator[_ClaimBase]:
        """Все утверждения карточки во всех блоках."""
        yield from self.event.facts
        yield from self.why_it_matters
        yield from self.risks
        yield from self.opportunities
        yield from self.actions
        yield from self.bank_view

    @model_validator(mode="after")
    def _check_references(self) -> Self:
        source_ids = [s.id for s in self.sources]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("id источников в sources повторяются")
        feature_refs = [f.ref for f in self.relevance.matched_features]
        if len(feature_refs) != len(set(feature_refs)):
            raise ValueError("ref признаков в relevance.matched_features повторяются")

        known_sources, known_features = set(source_ids), set(feature_refs)
        missing_sources: set[str] = set()
        missing_features: set[str] = set()
        for claim in self.claims():
            missing_sources.update(s for s in claim.source_ids if s not in known_sources)
            missing_features.update(f for f in claim.feature_refs if f not in known_features)
        if missing_sources:
            raise ValueError(f"source_ids без записи в sources: {', '.join(sorted(missing_sources))}")
        if missing_features:
            raise ValueError(
                f"feature_refs без записи в relevance.matched_features: {', '.join(sorted(missing_features))}"
            )
        return self
