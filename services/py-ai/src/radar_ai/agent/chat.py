"""Чат по карточке: точечные уточнения, поиск оснований и проверка черновика в рамках бюджета."""

import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from radar_ai.agent.common import LLMOutput, load_prompt
from radar_ai.agent.evidence import (
    CLARIFY,
    Snapshot,
    Verdict,
    accepted_verdict,
    action_claim,
    card_claims,
    excerpt_of,
    intent,
    matching_action,
    previous_claims,
    previous_sources,
    quantities,
    question_key,
    select,
    with_excerpts,
)
from radar_ai.llm.client import LLMClient, LLMError, Usage, dumps
from radar_ai.research.search import ResearchHit
from radar_ai.schemas.insight import Claim

Event = dict[str, Any]
Search = Callable[[str, list[str]], Awaitable[list[ResearchHit]]]

TOOLS = (
    "get_event_facts",
    "get_card_analysis",
    "get_company_profile",
    "get_counterparty_exposure",
    "search_alfa_research",
)
MAX_CLAIMS = 12  # Answer.claims.maxItems


class Turn(BaseModel):
    question: str = Field(max_length=1000)
    answer: str = Field(max_length=2000)
    snapshot: Snapshot | None = None


class ChatRequest(BaseModel):
    """Тело запроса от go-api (ChatRequest). Карточку и профиль go-api уже проверил по схемам."""

    request_id: str
    user_id: str
    company_id: str
    role: str
    insight_id: str
    question: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = Field(default_factory=list, max_length=4)
    insight: dict[str, Any]
    profile: dict[str, Any] | None
    budget: dict[str, int | None]


class Plan(LLMOutput):
    plan: str
    tools: list[str]


class DraftClaim(LLMOutput):
    kind: Literal["fact", "alfa_view", "ai_inference"]
    text: str
    source_ids: list[str] = Field(default_factory=list)
    feature_refs: list[str] = Field(default_factory=list)


class Draft(LLMOutput):
    outcome: Literal["answered", "insufficient_data", "out_of_scope"]
    claims: list[DraftClaim] = Field(default_factory=list)
    data_gaps: list[str] = Field(default_factory=list)


@dataclass
class ToolResult:
    summary: str
    data: Any
    source_ids: list[str] = field(default_factory=list)
    feature_refs: list[str] = field(default_factory=list)
    new_sources: list[dict] = field(default_factory=list)


# ---------- инструменты: только данные запроса и базы, без сети ----------


def _claims(items: list[dict]) -> list[dict]:
    keys = ("kind", "text", "source_ids", "citations", "feature_refs", "action_type")
    return [{key: claim[key] for key in keys if key in claim} for claim in items]


def _ids_of(items: list[dict]) -> list[str]:
    return sorted({sid for c in items for sid in c.get("source_ids", [])})


def tool_event_facts(req: ChatRequest) -> ToolResult:
    event = req.insight["event"]
    facts = event["facts"]
    return ToolResult(
        f"Фактов события: {len(facts)}", {"title": event["title"], "facts": _claims(facts)}, _ids_of(facts)
    )


def tool_card_analysis(req: ChatRequest) -> ToolResult:
    card = req.insight
    parts = {k: card.get(k, []) for k in ("why_it_matters", "risks", "opportunities", "actions")}
    used = [c for items in parts.values() for c in items]
    summary = (
        f"Выводов карточки: почему важно — {len(parts['why_it_matters'])}, рисков — {len(parts['risks'])}, "
        f"возможностей — {len(parts['opportunities'])}, действий — {len(parts['actions'])}"
    )
    data = {k: _claims(v) for k, v in parts.items()}
    refs = sorted({r for c in used for r in c.get("feature_refs", [])})
    return ToolResult(summary, data, _ids_of(used), refs)


def tool_company_profile(req: ChatRequest) -> ToolResult:
    features = req.insight["relevance"]["matched_features"]
    profile_sources = [s["id"] for s in req.insight["sources"] if s["type"] == "profile"]
    p = req.profile or {}
    data = {
        "matched_features": features,
        "industry": p.get("industry"),
        "scale": p.get("scale"),
        "location": p.get("location"),
        "bank_products": p.get("bank_products"),
        "foreign_trade": p.get("foreign_trade"),
        "data_gaps": p.get("data_gaps", []),
    }
    labels = "; ".join(f["label"] for f in features) or "признаков в карточке нет"
    return ToolResult(f"Признаки компании: {labels}"[:500], data, profile_sources, [f["ref"] for f in features])


def tool_counterparty_exposure(req: ChatRequest) -> ToolResult:
    graph_sources = [s for s in req.insight["sources"] if s["type"] == "graph"]
    exposure = (req.profile or {}).get("counterparties")
    data = {"from_card": [{"id": s["id"], "title": s["title"]} for s in graph_sources], "payments": exposure}
    summary = f"Связей в графе платежей из карточки: {len(graph_sources)}"
    if exposure:
        inc, out = exposure["incoming"], exposure["outgoing"]
        summary += f"; покупателей — {inc['counterparties_count']}, поставщиков — {out['counterparties_count']}"
    else:
        summary += "; данных о платежах в профиле нет"
    graph_refs = [f["ref"] for f in req.insight["relevance"]["matched_features"] if f["ref"].startswith("counterparty")]
    return ToolResult(summary, data, [s["id"] for s in graph_sources], graph_refs)


async def tool_alfa_research(req: ChatRequest, search: Search | None) -> ToolResult:
    card = req.insight
    bank_view = card.get("bank_view", [])
    known = [s["id"] for s in card["sources"]]
    known.extend(previous_sources(req.history, known))
    hits: list[ResearchHit] = []
    if search is not None:
        previous = [turn.question for turn in req.history[-1:]]
        query = " ".join([*previous, req.question, card["event"]["title"]])
        hits = await search(query, known)
    new_sources = [h.as_source() for h in hits]
    data = {
        "bank_view_in_card": _claims(bank_view),
        "new_sources": [{"id": s["id"], "title": s["title"], "excerpt": s["excerpt"]} for s in new_sources],
    }
    summary = f"Позиций банка в карточке: {len(bank_view)}; новых фрагментов аналитики: {len(hits)}"
    return ToolResult(summary, data, _ids_of(bank_view) + [h.source_id for h in hits], new_sources=new_sources)


# ---------- критик: ссылки и метки, по тем же правилам, что проверяет go-api ----------


def critique(draft: Draft, known_sources: set[str], known_features: set[str]) -> list[str]:
    issues: list[str] = []
    if draft.outcome == "answered" and not draft.claims:
        issues.append("outcome=answered, но нет ни одного утверждения")
    if len(draft.claims) > MAX_CLAIMS:
        issues.append(f"утверждений больше {MAX_CLAIMS}")
    for i, c in enumerate(draft.claims, 1):
        bad = [s for s in c.source_ids if s not in known_sources]
        if bad:
            issues.append(f"утверждение {i}: source_id {bad} нет среди источников")
        bad_refs = [r for r in c.feature_refs if r not in known_features]
        if bad_refs:
            issues.append(f"утверждение {i}: feature_refs {bad_refs} нет среди matched_features")
        if c.kind == "fact" and not c.source_ids:
            issues.append(f"утверждение {i}: факт без источника")
        if c.kind == "alfa_view" and not any(s.startswith("alfa:") for s in c.source_ids):
            issues.append(f"утверждение {i}: позиция банка без источника alfa:")
    return issues


# ---------- цикл ----------


class ChatAgent:
    def __init__(
        self,
        llm: LLMClient | None,
        *,
        search: Search | None = None,
        max_critic_iterations: int = 2,
        max_tokens: int | None = None,
    ) -> None:
        self.llm = llm
        self.search = search
        self.max_critic_iterations = max_critic_iterations
        self.max_tokens = max_tokens
        self._seq = 0
        self._open: Callable[..., Event] | None = None  # незавершённый шаг: при сбое закрываем его статусом error

    async def run(self, req: ChatRequest) -> AsyncIterator[Event]:
        """Поток событий step… → answer | error → done. Исключения не выпускает: ошибка — событие error."""
        route = None
        try:
            route = intent(req.question, req.history, req.insight.get("actions", []))
            async for ev in self._run(req, route):
                yield ev
        except Exception as e:  # noqa: BLE001 — сбой агента не должен рвать поток без done
            if self._open is not None:
                yield self._open("error", "Шаг прерван ошибкой")
            if isinstance(e, LLMError):
                if route:
                    async for ev in self._direct(req, route, reason=e.code):
                        yield ev
                else:
                    yield {"type": "error", "code": e.code, "message": e.message[:500]}
            else:
                yield {"type": "error", "code": "ai_internal_error", "message": "внутренняя ошибка агента"}
        u = self.llm.usage if self.llm else Usage()
        yield {
            "type": "done",
            "trace_id": None,
            "usage": {"prompt_tokens": u.prompt_tokens, "completion_tokens": u.completion_tokens, "cost_rub": None},
        }

    def _step(self, stage: str, name: str) -> tuple[Event, Callable[..., Event]]:
        self._seq += 1
        seq, started = self._seq, time.monotonic()
        running = _step_event(seq, stage, name, "running")

        def finish(status: str = "ok", summary: str | None = None, sources=(), refs=()) -> Event:
            self._open = None
            ms = int((time.monotonic() - started) * 1000)
            return _step_event(seq, stage, name, status, summary, list(sources), list(refs), ms)

        self._open = finish
        return running, finish

    def _max_tokens(self, req: ChatRequest, wanted: int) -> int:
        if self.max_tokens is not None:
            wanted = self.max_tokens
        limit = req.budget.get("max_tokens")
        if limit is None:
            return wanted
        left = limit - self.llm.usage.total
        if left <= 200:
            raise LLMError("quota_exceeded", "исчерпан дневной лимит токенов")
        return min(wanted, left)

    async def _verify(self, req, claim, excerpts, *, additional=False, use_model=True):
        """Only cited excerpts enter the verifier. Check its suggested quotes again locally."""
        excerpts = {sid: excerpt for sid, excerpt in excerpts.items() if excerpt}
        if not excerpts:
            return []
        if not quantities(claim["text"]) <= quantities(" ".join(excerpts.values())):
            return []
        for sid, excerpt in excerpts.items():
            if claim["text"].strip() == excerpt.strip():
                return [{"source_id": sid, "quote": excerpt}]
        if self.llm is None or not use_model:
            return []
        messages = [
            {"role": "system", "content": load_prompt("chat_verify")},
            {
                "role": "user",
                "content": dumps(
                    {
                        "claim": claim["text"],
                        "kind": claim["kind"],
                        "additional_confirmation": additional,
                        "excerpts": excerpts,
                    }
                ),
            },
        ]
        try:
            verdict = await self.llm.structured("chat", Verdict, messages, max_tokens=self._max_tokens(req, 1200))
        except LLMError:
            return []
        return accepted_verdict(claim["text"], verdict, excerpts)

    async def _new_evidence(self, query, known_sources):
        if self.search is None:
            return None
        try:
            hits = await self.search(query, list(known_sources))
        except Exception:  # noqa: BLE001 — retrieval failure is recoverable
            return None
        sources = {}
        for hit in hits:
            if hit.source_id not in known_sources and hit.source_id not in sources:
                sources[hit.source_id] = hit.as_source()
        return sources

    async def _direct(self, req, route, *, reason=None):
        card = req.insight
        sources = {s["id"]: s for s in card["sources"]}
        card_ids = set(sources)
        sources.update(previous_sources(req.history, card_ids))
        gaps = []
        claims = []
        running, finish = self._step("tool", "retrieve_verified_card_claims")
        yield running
        if route == "risks":
            claims = [with_excerpts(c, sources) for c in card["risks"][:MAX_CLAIMS]]
            if not claims:
                gaps.append("В карточке нет описанных рисков.")
        elif route == "actions":
            actions = card.get("actions", [])
            selected = matching_action(req.question, actions)
            relevant = (
                [selected]
                if selected is not None
                else [action for action in actions if action["action_type"] in {"step", "question"}]
            )
            claims = [action_claim(action, sources) for action in relevant[:MAX_CLAIMS]]
            if not claims:
                gaps.append("В разделе «Что можно сделать» нет готовых действий или вопросов для проверки.")
        else:
            options = previous_claims(req.history, card)
            selected = select(req.question, options)
            if (
                selected
                and all(s in sources for s in selected["source_ids"])
                and set(selected["feature_refs"]) <= {f["ref"] for f in card["relevance"]["matched_features"]}
            ):
                claims = [with_excerpts(selected, sources)]
            else:
                gaps.append(CLARIFY)
        if route == "actions":
            yield finish(
                summary=f"Пунктов из раздела «Что можно сделать»: {len(claims)}",
                sources=_ids_of(claims),
                refs=sorted({ref for claim in claims for ref in claim["feature_refs"]}),
            )
        else:
            yield finish(summary="Выбраны утверждения: " + str(len(claims)))
        if route == "basis" and claims and not claims[0].get("citations"):
            gaps.append("Для этого вывода в источниках нет сохранённой цитаты.")
        if route == "more" and claims:
            target = claims[0]
            running, finish = self._step("tool", "search_alfa_research")
            yield running
            query = target["text"] + " " + card["event"]["title"]
            candidates = await self._new_evidence(query, sources)
            if candidates is None:
                gaps.append("Поиск по аналитике сейчас недоступен.")
                yield finish("error", "Поиск по аналитике недоступен")
            else:
                yield finish(summary=f"Найдено новых фрагментов: {len(candidates)}")
            added = []
            if candidates:
                running, finish = self._step("critic", "verify_additional_evidence")
                yield running
                for sid, source in candidates.items():
                    quotes = await self._verify(
                        req, target, {sid: source["excerpt"]}, additional=True, use_model=reason is None
                    )
                    if quotes:
                        added.append(sid)
                        target.setdefault("citations", []).extend(quotes)
                        sources[sid] = source
                target["source_ids"] = [*target["source_ids"], *added]
                yield finish(summary=f"Подтверждающих источников: {len(added)}", sources=added)
            if not added:
                gaps.append(f"Дополнительного подтверждения для вывода «{target['text']}» получить не удалось.")
        used = {sid for c in claims for sid in c["source_ids"]}
        outcome = "insufficient_data" if gaps else "answered"
        if reason:
            gaps.append(f"LLM-агент недоступен ({reason}): использованы проверенные сведения.")
        yield {
            "type": "answer",
            "claims": claims,
            "data_gaps": gaps,
            "outcome": outcome,
            "sources": [s for sid, s in sources.items() if sid in used - card_ids],
        }

    async def _ground(self, req, draft_claim, sources):
        c = draft_claim.model_dump()
        for original in card_claims(req.insight):
            if all(c[key] == original.get(key, []) for key in ("text", "kind", "source_ids", "feature_refs")):
                return with_excerpts(original, sources)
        quotes = await self._verify(req, c, {sid: excerpt_of(sources.get(sid, {})) for sid in c["source_ids"]})
        if quotes:
            c["source_ids"] = list(dict.fromkeys(q["source_id"] for q in quotes))
            if c["kind"] == "alfa_view" and not any(s.startswith("alfa:") for s in c["source_ids"]):
                return None
            c["citations"] = quotes
            return c
        return None

    async def _run(self, req: ChatRequest, route: str | None) -> AsyncIterator[Event]:
        if route and (self.llm is None or route == "risks"):
            async for event in self._direct(req, route):
                yield event
            return
        if self.llm is None:
            raise LLMError("ai_not_configured", "Модель недоступна")
        card = req.insight
        known_sources = {s["id"] for s in card["sources"]}
        known_features = {f["ref"] for f in card["relevance"]["matched_features"]}
        question = req.question.strip()
        action_questions = {
            question_key(action["text"]) for action in card.get("actions", []) if action["action_type"] == "question"
        }
        questions_to_exclude = action_questions | {question_key(question)}
        history = []
        for turn in req.history:
            history.extend(
                [
                    {"role": "user", "content": turn.question},
                    {
                        "role": "assistant",
                        "content": dumps(
                            [{"text": c.text, "kind": c.kind, "source_ids": c.source_ids} for c in turn.snapshot.claims]
                        )
                        if turn.snapshot and turn.snapshot.claims
                        else turn.answer,
                    },
                ]
            )

        # 1. План: модель сама выбирает инструменты под вопрос.
        running, finish = self._step("plan", "plan")
        yield running
        plan = await self.llm.structured(
            "plan",
            Plan,
            [
                {"role": "system", "content": load_prompt("chat_plan")},
                *history,
                {
                    "role": "user",
                    "content": f"<event>{card['event']['title']}</event>\n<question>{question}</question>",
                },
            ],
            max_tokens=self._max_tokens(req, 1200),
        )
        tools = [t for t in dict.fromkeys(plan.tools) if t in TOOLS] or ["get_event_facts", "get_card_analysis"]
        if route in {"actions", "basis", "more"} and "get_card_analysis" not in tools:
            tools.insert(0, "get_card_analysis")
        if route == "more" and "search_alfa_research" not in tools:
            tools.append("search_alfa_research")
        yield finish(summary=f"{plan.plan.strip()} Инструменты: {', '.join(tools)}."[:500])

        # 2. Инструменты.
        results: dict[str, Any] = {}
        new_sources = list(previous_sources(req.history, known_sources).values())
        known_sources.update(s["id"] for s in new_sources)
        for name in tools:
            running, finish = self._step("tool", name)
            yield running
            try:
                result = await self._call_tool(name, req)
            except Exception:  # noqa: BLE001 — один инструмент не валит ответ: агент работает с тем, что есть
                yield finish("error", "Инструмент недоступен, отвечаю без него")
                continue
            results[name] = result.data
            new_sources.extend(s for s in result.new_sources if s["id"] not in {n["id"] for n in new_sources})
            src = [s for s in result.source_ids if s in known_sources or s in {n["id"] for n in result.new_sources}]
            yield finish(
                summary=result.summary, sources=src, refs=[r for r in result.feature_refs if r in known_features]
            )
        known_sources |= {s["id"] for s in new_sources}

        # 3. Черновик ответа.
        running, finish = self._step("llm", "draft_answer")
        yield running
        context = {
            "role": req.role,
            "headline": card["headline"],
            "sources": [
                {"id": s["id"], "type": s["type"], "title": s["title"], "excerpt": s.get("excerpt")}
                for s in [*card["sources"], *new_sources]
            ],
            "matched_features": card["relevance"]["matched_features"],
        }
        if route in {"basis", "more"}:
            context["selected_claim"] = select(question, previous_claims(req.history, card))
        messages = [
            {"role": "system", "content": load_prompt("chat_answer")},
            *history,
            {
                "role": "user",
                "content": f"<card>{dumps(context)}</card>\n<tools>{dumps(results)}</tools>\n<question>{question}</question>",
            },
        ]
        has_fallback = bool(self.llm.chat_fallback_model)
        timeout = self.llm.timeout
        fallback_timeout = timeout / 3 if has_fallback and timeout is not None else None
        try:
            draft = await self.llm.structured(
                "chat",
                Draft,
                messages,
                max_tokens=self._max_tokens(req, 3000),
                timeout=timeout - (fallback_timeout or 0) if timeout is not None else None,
            )
        except LLMError as e:
            if e.code != "ai_timeout" or not has_fallback:
                raise
            yield finish("error", "Основная модель не успела подготовить черновик")
            running, finish = self._step("llm", "draft_answer_fallback")
            yield running
            draft = await self.llm.structured(
                "chat_fallback",
                Draft,
                messages,
                max_tokens=self._max_tokens(req, 3000),
                timeout=fallback_timeout,
            )
        yield finish(summary=f"Черновик: утверждений — {len(draft.claims)}")

        # 4. Критик и доработка.
        sources = {s["id"]: s for s in [*card["sources"], *new_sources]}
        searched_gap = False
        search_failed = False
        for iteration in range(self.max_critic_iterations + 1):
            running, finish = self._step("critic", "critic")
            yield running
            claims, missing = [], []
            issues = critique(draft, known_sources, known_features)
            for c in draft.claims[:MAX_CLAIMS]:
                text = c.text.strip()
                if text.endswith("?") or question_key(text) in questions_to_exclude:
                    issues.append("Вместо ответа дан вопрос. Ответь по существу или укажи, каких данных не хватает.")
                    continue
                single = Draft(outcome="answered", claims=[c])
                grounded = None
                if not critique(single, known_sources, known_features):
                    grounded = await self._ground(req, c, sources)
                if grounded:
                    try:
                        claims.append(Claim.model_validate(grounded).model_dump(mode="json"))
                        continue
                    except ValidationError:
                        pass
                missing.append(c.text)
                issues.append(f"Нет подтверждения в указанном источнике для «{c.text}».")
            yield finish(summary=(issues[0] if issues else "Проверены основания утверждений")[:500])
            gaps = [*draft.data_gaps, *missing]
            if draft.outcome == "insufficient_data" and not gaps:
                gaps.append(req.question)
            if gaps and self.search and not searched_gap and draft.outcome != "out_of_scope":
                searched_gap = True
                running, finish = self._step("tool", "search_alfa_research")
                yield running
                context = [turn.question for turn in req.history[-1:]]
                query = " ".join([*missing, *draft.data_gaps, *context, req.question, card["event"]["title"]])
                added = await self._new_evidence(query, sources)
                if added is None:
                    search_failed = True
                    yield finish("error", "Поиск недостающих оснований недоступен")
                else:
                    yield finish(summary=f"Новых фрагментов для проверки: {len(added)}")
                    if added:
                        sources.update(added)
                        new_sources.extend(added.values())
                        known_sources.update(added)
                        messages.append(
                            {"role": "user", "content": "<tools>" + dumps(list(added.values())) + "</tools>"}
                        )
                        issues.append("Проверь найденные фрагменты и восполни пробел, если они его подтверждают.")
            if not issues or iteration == self.max_critic_iterations:
                break
            running, finish = self._step("revise", "revise_answer")
            yield running
            fix = [
                *messages,
                {"role": "assistant", "content": draft.model_dump_json()},
                {"role": "user", "content": "Исправь ответ по замечаниям проверки:\n- " + "\n- ".join(issues)},
            ]
            try:
                draft = await self.llm.structured("chat", Draft, fix, max_tokens=self._max_tokens(req, 3000))
            except LLMError:
                yield finish("error", "Доработка недоступна, сохранены только проверенные утверждения")
                break
            yield finish(summary="Ответ исправлен по замечаниям критика")

        # 5. Итог: то, что критик не добился от модели, чиним сами — go-api не примет выдуманные ссылки.
        running, finish = self._step("final", "final")
        yield running
        outcome = draft.outcome
        gaps = [g for g in draft.data_gaps if g.strip()]
        gaps.extend(f"Не удалось подтвердить: «{t}»." for t in missing)
        if search_failed and gaps:
            gaps.append("Поиск дополнительных материалов сейчас недоступен.")
        if outcome == "answered" and not claims:
            outcome = "insufficient_data"
        if outcome == "insufficient_data" and not gaps:
            gaps = ["Ответ не удалось обосновать источниками карточки."]
        cited = {s for c in claims for s in c["source_ids"]}
        yield finish(summary=f"Утверждений в ответе: {len(claims)}")
        yield {
            "type": "answer",
            "outcome": outcome,
            "claims": claims,
            "sources": [s for s in new_sources if s["id"] in cited],
            "data_gaps": gaps,
        }

    async def _call_tool(self, name: str, req: ChatRequest) -> ToolResult:
        match name:
            case "get_event_facts":
                return tool_event_facts(req)
            case "get_card_analysis":
                return tool_card_analysis(req)
            case "get_company_profile":
                return tool_company_profile(req)
            case "get_counterparty_exposure":
                return tool_counterparty_exposure(req)
            case "search_alfa_research":
                return await tool_alfa_research(req, self.search)
        raise ValueError(name)


def _step_event(
    seq: int,
    stage: str,
    name: str,
    status: str,
    summary: str | None = None,
    sources: list[str] | None = None,
    refs: list[str] | None = None,
    duration_ms: int | None = None,
) -> Event:
    return {
        "type": "step",
        "seq": seq,
        "stage": stage,
        "name": name,
        "status": status,
        "summary": summary,
        "source_ids": sources or [],
        "feature_refs": refs or [],
        "duration_ms": duration_ms,
    }
