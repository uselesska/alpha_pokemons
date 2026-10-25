"""Проверка новости для компании и роли (POST /agent/insight, contracts/internal-api/ai-api.yaml) — критерий 5.

Новость, которой нет в ленте: администратор вставляет ссылку или текст, go-api скачивает её и присылает
вместе с профилем компании. Цикл:

1. признаки компании — из профиля, без LLM: каталог признаков с источниками `profile:…` / `graph:…`;
2. значимость (LLM) — важна ли новость этой компании и роли и через какие признаки; если нет — ответ без карточки;
3. черновик карточки (LLM) — 6 блоков кейса со ссылками только на выданные источники и признаки;
4. критик — карточка собирается через `schemas.Insight` (те же правила, что проверяет go-api); ошибки → одна
   доработка LLM, затем починка оставшегося: выдуманные ссылки убираются, факт без опоры получает ссылку на новость.

Результат — `AnalysisResult`: `{outcome, explanation, insight}`; insight только при outcome = relevant.
"""

import hashlib
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError

from radar_ai.agent.common import LLMOutput, load_prompt
from radar_ai.llm.client import LLMClient, dumps
from radar_ai.research.search import ResearchHit
from radar_ai.schemas.insight import Insight

Search = Callable[[str, list[str]], Awaitable[list[ResearchHit]]]

# Продукты банка из профиля → признак и подпись. Коды признаков — поля CSV кейса, как в карточках-фикстурах.
PRODUCTS = {
    "loans": ("CL_PRODUCT_LOA_MARK", "Кредиты в Альфа-Банке"),
    "leasing": ("CL_PRODUCT_LEA_MARK", "Лизинг в Альфа-Банке"),
    "deposits": ("CL_PRODUCT_DEP_MARK", "Депозиты в Альфа-Банке"),
    "payroll": ("CL_PRODUCT_ZPP_MARK", "Зарплатный проект в Альфа-Банке"),
    "guarantees": ("CL_PRODUCT_GAR_MARK", "Банковские гарантии в Альфа-Банке"),
    "rko": ("CL_PRODUCT_RKO_MARK", "Расчётно-кассовое обслуживание в Альфа-Банке"),
    "factoring": ("FACTORING_MARK", "Факторинг в Альфа-Банке"),
}
SLUG = re.compile(r"^[a-z][a-z0-9_]*$")


class InsightRequest(BaseModel):
    """Тело запроса от go-api (InsightRequest). Профиль go-api уже проверил по схеме CompanyProfile."""

    class News(BaseModel):
        link: str | None = None
        title: str = Field(min_length=1, max_length=500)
        text: str = Field(min_length=1, max_length=60000)

    request_id: str
    user_id: str
    company_id: str
    role: str
    profile: dict[str, Any]
    news: News


# ---------- ответы модели ----------


class Relevance(LLMOutput):
    outcome: Literal["relevant", "not_relevant", "insufficient_data"]
    explanation: str
    event_title: str
    event_type: str
    matched_refs: list[str] = Field(default_factory=list)
    direction: Literal["risk", "opportunity", "mixed", "neutral"] = "neutral"
    level: Literal["low", "medium", "high"] = "medium"
    impact_score: float = 0.5
    relevance_score: float = 0.5


class CardClaim(LLMOutput):
    kind: Literal["fact", "alfa_view", "ai_inference"]
    text: str
    source_ids: list[str] = Field(default_factory=list)
    feature_refs: list[str] = Field(default_factory=list)


class CardConsequence(CardClaim):
    level: Literal["low", "medium", "high"] = "medium"
    horizon: Literal["short", "medium", "long"] | None = None


class CardAction(CardClaim):
    action_type: Literal["step", "question", "scenario"] = "step"
    bank_product: str | None = None


class CardDraft(LLMOutput):
    headline: str
    facts: list[CardClaim] = Field(default_factory=list)
    why_it_matters: list[CardClaim] = Field(default_factory=list)
    risks: list[CardConsequence] = Field(default_factory=list)
    opportunities: list[CardConsequence] = Field(default_factory=list)
    actions: list[CardAction] = Field(default_factory=list)
    bank_view: list[CardClaim] = Field(default_factory=list)
    confidence: Literal["low", "medium", "high"] = "medium"
    data_gaps: list[str] = Field(default_factory=list)


# ---------- признаки компании и источники: из профиля, без LLM ----------


@dataclass
class Feature:
    ref: str
    label: str
    source: dict[str, Any]


def _source(sid: str, stype: str, title: str) -> dict[str, Any]:
    return {"id": sid, "type": stype, "title": title, "publisher": None, "url": None,
            "published_at": None, "excerpt": None, "stale": False}  # fmt: skip


def _money(value: Any) -> str:
    n = float(value)
    return f"{n / 1e9:.1f} млрд ₽".replace(".0 ", " ") if n >= 1e9 else f"{n / 1e6:.0f} млн ₽"


def company_features(profile: dict[str, Any]) -> list[Feature]:
    """Признаки, через которые новость может задеть компанию. ref и source_id — как в карточках-фикстурах."""
    out: list[Feature] = []

    def add(ref: str, label: str, sid: str, stype: str = "profile") -> None:
        out.append(Feature(ref, label, _source(sid, stype, label)))

    industry = profile.get("industry") or {}
    if industry.get("okved_name"):
        add("MAINOKVED_CODE", f"Отрасль: {industry['okved_name']} (ОКВЭД {industry.get('okved_code')})",
            "profile:MAINOKVED_CODE")  # fmt: skip
    revenue = (profile.get("scale") or {}).get("annual_revenue_rub")
    if revenue:
        add("REVENUE_COMPANY", f"Годовая выручка {_money(revenue)}", "profile:REVENUE_COMPANY")
    region = (profile.get("location") or {}).get("region")
    if region:
        add("REGION", f"Регион: {region}", "profile:REGION")
    for key, (ref, label) in PRODUCTS.items():
        if (profile.get("bank_products") or {}).get(key):
            add(ref, label, f"profile:{ref}")
    ved = profile.get("foreign_trade") or {}
    if ved.get("has_customs_data") and ved.get("countries"):
        countries = ", ".join(c.title() for c in ved["countries"][:6])
        add("FTS_COUNTRY_NAME", f"ВЭД: {countries}", "profile:FTS_COUNTRY_NAME")
    group = profile.get("group") or {}
    if group.get("id"):
        add("GROUP_ID", f"Группа компаний {group['id']}", "profile:GROUP_ID")
    flows = (profile.get("counterparties") or {}).items()
    for direction, exposure in flows:
        who, ref_prefix = (
            ("Покупатели", "counterparty_okved") if direction == "incoming" else ("Поставщики", "supplier_okved")
        )
        graph = "buyers_okved" if direction == "incoming" else "suppliers_okved"
        for ind in (exposure or {}).get("top_industries", [])[:3]:
            share = round(float(ind["payment_share"]) * 100)
            side = "входящих" if direction == "incoming" else "исходящих"
            add(f"{ref_prefix}:{ind['okved_class']}", f"{who} из ОКВЭД {ind['okved_class']} — {share}% {side} платежей",
                f"graph:{graph}:{ind['okved_class']}", "graph")  # fmt: skip
    return out


def news_source(req: InsightRequest, published_at: str) -> dict[str, Any]:
    news = req.news
    digest = hashlib.sha1(f"{news.link or ''}|{news.title}".encode()).hexdigest()[:12]
    host = urlparse(news.link).hostname if news.link else None
    return {
        "id": f"news:checked_{digest}",
        "type": "news",
        "title": news.title.strip()[:300],
        "publisher": host or "Новость, добавленная администратором",
        "url": news.link if news.link and news.link.startswith(("http://", "https://")) else None,
        "published_at": published_at,
        "excerpt": " ".join(news.text.split())[:400],
        "stale": False,
    }


# ---------- агент ----------


class AnalysisAgent:
    def __init__(self, llm: LLMClient, *, search: Search | None = None, max_critic_iterations: int = 1) -> None:
        self.llm = llm
        self.search = search
        self.max_critic_iterations = max_critic_iterations

    async def run(self, req: InsightRequest) -> dict[str, Any]:
        now = datetime.now(UTC).replace(microsecond=0)
        now_iso = now.isoformat().replace("+00:00", "Z")
        features = company_features(req.profile)
        news = news_source(req, now_iso)
        company = {
            "features": [{"ref": f.ref, "label": f.label} for f in features],
            "profile": {
                k: req.profile.get(k) for k in ("industry", "scale", "location", "bank_products", "foreign_trade")
            },
        }
        news_block = f"<news><title>{req.news.title}</title><text>{req.news.text[:20000]}</text></news>"

        # 2. Значимость.
        relevance = await self.llm.structured(
            "chat",
            Relevance,
            [
                {"role": "system", "content": load_prompt("analysis_relevance")},
                {
                    "role": "user",
                    "content": f"<company>{dumps(company)}</company>\n<role>{req.role}</role>\n{news_block}",
                },
            ],
            max_tokens=2000,
        )
        explanation = relevance.explanation.strip()[:4000] or "Модель не объяснила вывод."
        by_ref = {f.ref: f for f in features}
        matched = [by_ref[r] for r in dict.fromkeys(relevance.matched_refs) if r in by_ref]
        if relevance.outcome != "relevant":
            return {"outcome": relevance.outcome, "explanation": explanation, "insight": None}
        if not matched:
            return {
                "outcome": "not_relevant",
                "explanation": f"{explanation} Связь с признаками компании не подтверждена.",
                "insight": None,
            }

        # Аналитика банка по теме новости — если фрагменты загружены в research_chunks.
        alfa: list[dict[str, Any]] = []
        if self.search is not None:
            try:
                alfa = [h.as_source() for h in await self.search(f"{relevance.event_title} {req.news.title}", [])]
            except Exception:  # noqa: BLE001 — без аналитики карточка всё равно строится, bank_view будет пустым
                alfa = []
        sources = [news] + [f.source for f in matched] + alfa
        known_sources = {s["id"] for s in sources}
        known_refs = {f.ref for f in matched}

        # 3. Черновик карточки.
        context = (
            f"<company>{dumps(company)}</company>\n<role>{req.role}</role>\n{news_block}\n"
            f"<sources>{dumps([{'id': s['id'], 'type': s['type'], 'title': s['title']} for s in sources])}</sources>\n"
            f"<relevance>{dumps({'explanation': explanation, 'matched_features': [{'ref': f.ref, 'label': f.label} for f in matched]})}</relevance>"
        )
        messages = [
            {"role": "system", "content": load_prompt("analysis_draft")},
            {"role": "user", "content": context},
        ]
        draft = await self.llm.structured("chat", CardDraft, messages, max_tokens=6000)

        # 4. Критик: карточка через Insight — при ошибке одна доработка, затем починка.
        def assemble(d: CardDraft) -> dict[str, Any]:
            return {
                "schema_version": "1.0",
                "id": f"ins_{_safe(req.request_id)}",
                "company_id": req.company_id,
                "role": req.role,
                "created_at": now_iso,
                "headline": d.headline.strip()[:200],
                "impact": {
                    "direction": relevance.direction,
                    "level": relevance.level,
                    "score": _score(relevance.impact_score),
                },
                "event": {
                    "title": relevance.event_title.strip()[:300] or req.news.title[:300],
                    "event_type": relevance.event_type if SLUG.match(relevance.event_type or "") else "other",
                    "published_at": now_iso,
                    "facts": [c.model_dump() for c in d.facts],
                },
                "relevance": {
                    "score": _score(relevance.relevance_score),
                    "matched_features": [{"ref": f.ref, "label": f.label, "weight": None} for f in matched],
                    "explanation": explanation,
                },
                "why_it_matters": [c.model_dump() for c in d.why_it_matters],
                "risks": [c.model_dump() for c in d.risks],
                "opportunities": [c.model_dump() for c in d.opportunities],
                "actions": [{**c.model_dump(), "bank_product": _slug(c.bank_product)} for c in d.actions],
                "bank_view": [c.model_dump() for c in d.bank_view],
                "sources": sources,
                "confidence": d.confidence,
                "data_gaps": [g for g in d.data_gaps if g.strip()],
                "trace_id": f"tr_{_safe(req.request_id)}",
            }

        for iteration in range(self.max_critic_iterations + 1):
            issues = critique(draft, known_sources, known_refs)
            try:
                card = Insight.model_validate(assemble(draft))
                if not issues:
                    return {"outcome": "relevant", "explanation": explanation, "insight": card.model_dump(mode="json")}
            except ValidationError as e:
                issues += [f"{'.'.join(map(str, err['loc']))}: {err['msg']}" for err in e.errors()[:6]]
            if iteration == self.max_critic_iterations:
                break
            fix = [
                *messages,
                {"role": "assistant", "content": draft.model_dump_json()},
                {"role": "user", "content": "Исправь карточку по замечаниям проверки:\n- " + "\n- ".join(issues[:10])},
            ]
            draft = await self.llm.structured("chat", CardDraft, fix, max_tokens=6000)

        draft = repair(draft, known_sources, known_refs, news["id"], explanation)
        card = Insight.model_validate(assemble(draft))
        return {"outcome": "relevant", "explanation": explanation, "insight": card.model_dump(mode="json")}


def _claims(d: CardDraft) -> list[tuple[str, CardClaim]]:
    blocks = ("facts", "why_it_matters", "risks", "opportunities", "actions", "bank_view")
    return [(b, c) for b in blocks for c in getattr(d, b)]


def critique(d: CardDraft, known_sources: set[str], known_refs: set[str]) -> list[str]:
    issues = []
    if not d.facts:
        issues.append("facts пустой: нужен хотя бы один факт из новости")
    if not d.why_it_matters:
        issues.append("why_it_matters пустой")
    for block, c in _claims(d):
        if bad := [s for s in c.source_ids if s not in known_sources]:
            issues.append(f"{block}: source_ids {bad} нет в <sources>")
        if bad := [r for r in c.feature_refs if r not in known_refs]:
            issues.append(f"{block}: feature_refs {bad} нет в matched_features")
    return issues


def repair(d: CardDraft, known_sources: set[str], known_refs: set[str], news_id: str, explanation: str) -> CardDraft:
    """Последний рубеж: что модель не исправила, чиним сами, чтобы go-api получил карточку с проверяемыми ссылками."""

    def clean(c: CardClaim) -> CardClaim:
        c.source_ids = [s for s in dict.fromkeys(c.source_ids) if s in known_sources]
        c.feature_refs = [r for r in dict.fromkeys(c.feature_refs) if r in known_refs]
        if c.kind == "alfa_view" and not any(s.startswith("alfa:") for s in c.source_ids):
            c.kind = "ai_inference"
        return c

    for _, c in _claims(d):
        clean(c)
    for f in d.facts:  # факт — из новости: без опоры ссылаемся на неё
        f.kind = "fact"
        f.source_ids = f.source_ids or [news_id]
    moved = [c for c in d.bank_view if c.kind != "alfa_view"]
    d.bank_view = [c for c in d.bank_view if c.kind == "alfa_view"]
    d.why_it_matters += moved
    if not d.facts:
        d.facts = [CardClaim(kind="fact", text="Событие описано в добавленной новости.", source_ids=[news_id])]
    if not d.why_it_matters:
        d.why_it_matters = [CardClaim(kind="ai_inference", text=explanation, source_ids=[news_id])]
    return d


def _score(x: float) -> float:
    return min(max(float(x), 0.0), 1.0)


def _slug(value: str | None) -> str | None:
    return value if value and SLUG.match(value) else None


def _safe(request_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "_", request_id)[:80] or "check"
