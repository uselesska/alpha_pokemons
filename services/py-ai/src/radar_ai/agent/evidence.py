"""Claim selection, history resolution and constraints on evidence returned by the verifier."""

import re
from decimal import Decimal

from pydantic import BaseModel, Field

from radar_ai.agent.common import LLMOutput
from radar_ai.schemas.insight import Citation, Claim, Source

CLARIFY = "Уточните номер пункта или процитируйте вывод из предыдущего ответа."
ACTION_REQUEST = re.compile(
    r"(?:так[, ]+|а )?(?:"
    r"что (?:мне |нам )?(?:с этим |с этой новостью |в этой ситуации |дальше )?делать"
    r"(?: дальше| с этим| с этой новостью| в этой ситуации)?"
    r"|что (?:мне |нам )?(?:можно |нужно |стоит )?(?:сделать|предпринять)(?: дальше| с этим)?"
    r"|с чего начать|что проверить в первую очередь|какие (?:дальнейшие |следующие )?шаги)"
)
ACTION_MODAL = re.compile(
    r"(?P<condition>если .+?,\s*)?(?:стоит|следует|нужно|надо) ли\s+"
    r"(?P<action>(?:запросить|оценить|проверить|сверить|сравнить|"
    r"уточнить|подтвердить|пересчитать|подготовить|проверять)\b.+)",
    re.IGNORECASE,
)


class Snapshot(BaseModel):
    claims: list[Claim] = Field(max_length=12)
    sources: list[Source]
    data_gaps: list[str] = Field(default_factory=list)


class Verdict(LLMOutput):
    supported: bool
    citations: list[Citation]


def previous_sources(history, card_ids):
    return {
        s.id: s.model_dump(mode="json")
        for turn in history
        if turn.snapshot
        for s in turn.snapshot.sources
        if s.id not in card_ids
    }


def card_claims(card):
    return [
        *card["event"]["facts"],
        *(
            c
            for section in ("why_it_matters", "risks", "opportunities", "actions", "bank_view")
            for c in card.get(section, [])
            if c.get("action_type") != "question"
        ),
    ]


def visible(claim):
    return {k: claim[k] for k in ("kind", "text", "source_ids", "feature_refs", "citations") if k in claim}


def excerpt_of(source):
    if source.get("excerpt"):
        return source["excerpt"]
    # Profile and payment graph sources carry the actual field/value in their label.
    return source.get("title") if source.get("type") in {"profile", "graph"} else None


def with_excerpts(claim, sources):
    claim = visible(claim)
    citations = list(claim.get("citations", []))
    cited = {c["source_id"] for c in citations}
    for sid in claim["source_ids"]:
        excerpt = excerpt_of(sources.get(sid, {}))
        if excerpt and sid not in cited:
            citations.append({"source_id": sid, "quote": excerpt})
    if citations:
        claim["citations"] = citations
    return claim


def question_key(text):
    return " ".join(text.casefold().replace("ё", "е").strip(" ?!.").split())


def matching_action(question, actions):
    key = question_key(question)
    return next(
        (
            action
            for action in actions
            if action.get("action_type") in {"question", "step"} and question_key(action["text"]) == key
        ),
        None,
    )


def action_claim(action, sources):
    claim = with_excerpts(action, sources)
    if action["action_type"] == "step":
        return claim
    text = action["text"].strip()
    match = ACTION_MODAL.fullmatch(text.rstrip(" ?!."))
    if not match:
        return {**claim, "kind": "ai_inference", "text": f"Вопрос для проверки: {text}"}
    condition = match["condition"] or ""
    wording = f"{condition}стоит {match['action']}."
    return {**claim, "kind": "ai_inference", "text": wording[0].upper() + wording[1:]}


def intent(question, history, actions=()):
    q = question_key(question)
    if ACTION_REQUEST.fullmatch(q) or matching_action(question, actions) is not None:
        return "actions"
    if re.fullmatch(r"(?:а )?(?:(?:какие|перечисли|назови|покажи) )?(?:есть )?риски(?: для (?:нашей )?компании)?", q):
        return "risks"
    if re.search(r"(еще|дополнительн\w*|другие).{0,35}(подтвержден|доказательств|источник)|подтвержден\w* еще", q):
        return "more"
    if re.search(r"откуда (?:эт|так|вывод)|на чем основ|чем подтверж|какой источник|источник (?:для|этого)", q):
        return "basis"
    if history and re.fullmatch(r"(?:а )?почему", q):
        return "basis"
    if history and re.fullmatch(r"(?:а )?(?:почему|по пункту )?\s*(?:\d{1,2}|перв\w*|втор\w*|трет\w*)", q):
        last = history[-1]
        if last.snapshot and CLARIFY in last.snapshot.data_gaps and intent(last.question, []) == "more":
            return "more"
        return "basis"
    return None


def previous_claims(history, card):
    for turn in reversed(history):
        if turn.snapshot:
            if turn.snapshot.claims:
                return [c.model_dump(mode="json") for c in turn.snapshot.claims]
            if CLARIFY in turn.snapshot.data_gaps:
                continue
            return []
        by_text = {c["text"]: visible(c) for c in card_claims(card)}
        # A known fallback footer is not a numbered claim. Preserve unknown lines as placeholders.
        return [
            by_text.get(line)
            for line in turn.answer.splitlines()
            if not line.startswith(("Ответ основан только на проверенной карточке", "LLM-агент недоступен"))
        ]
    return []


def select(question, claims):
    q = question.casefold()
    quoted = re.findall(r'[«"]([^»"]+)[»"]', q)
    named = [
        c
        for c in claims
        if c
        and (
            c["text"].casefold().strip(".") in q
            or any(fragment.strip() and fragment in c["text"].casefold() for fragment in quoted)
        )
    ]
    if len(named) == 1:
        return named[0]
    ordinals = ("перв", "втор", "трет", "четверт", "пят", "шест", "седьм", "восьм", "девят", "десят")
    index = next((i for i, stem in enumerate(ordinals) if re.search(r"\b" + stem, q.replace("ё", "е"))), None)
    number = re.search(r"(?:№\s*|(?:пункт|вывод|риск)\w*\s+)(\d{1,2})\b", q) or re.fullmatch(r"\s*(\d{1,2})[.?! ]*", q)
    if number:
        index = int(number[1]) - 1
    if index is not None:
        return claims[index] if 0 <= index < len(claims) else None
    return claims[0] if len(claims) == 1 else None


def quantities(text):
    return {
        (Decimal(n.replace(",", ".")), unit)
        for n, unit in re.findall(r"(?<!\d)([−-]?\d+(?:[.,]\d+)?)[ \xa0]*(%?)", text.replace("−", "-"))
    }


def accepted_verdict(text, verdict, excerpts):
    quotes = [c.model_dump() for c in verdict.citations]
    if not verdict.supported or not quotes:
        return []
    if any(not q["quote"].strip() or q["quote"] not in excerpts.get(q["source_id"], "") for q in quotes):
        return []
    if not quantities(text) <= quantities(" ".join(q["quote"] for q in quotes)):
        return []
    return quotes
