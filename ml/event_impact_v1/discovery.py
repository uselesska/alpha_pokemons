"""Stage 1: deterministic event-only hypotheses with verifiable evidence chains."""

import re

from .contracts import (
    Condition,
    CorpusEvent,
    DiscoveryResult,
    EvidenceReference,
    Hypothesis,
    MechanismOrigin,
    fingerprint,
)
from .rules import RULES, RULES_FINGERPRINT, RULES_VERSION

# Bind the action to the economic entity; do not match unrelated words across sentences.
BRIDGE = r"(?:\s+(?:был[аи]?|будет|будут|может|могут|быть|снова|вновь|резко|существенно|значительно|дополнительно|сразу|также|поэтапно|предлагается|планируется|свою|размер|уровень)){0,3}\s+"
SEPARATOR = re.compile(r"(?<=[.!?;])\s+|\n+")
NEGATION = re.compile(
    r"\b(?:не\s+(?:(?:стал[аи]?|будет|будут|планирует)\s+)?|никогда\s+)$", re.IGNORECASE
)
WITHDRAWAL = re.compile(
    r"\b(?:отмен[а-яё]*|опроверг[а-яё]*|отрица[а-яё]*|исправ[а-яё]*)\b", re.IGNORECASE
)
HYPOTHETICAL = re.compile(
    r"\b(?:проект[а-яё]*|предлага[а-яё]*|прогноз[а-яё]*|ожида[а-яё]*|планиру[а-яё]*|обсужда[а-яё]*|proposal|forecast|expected)\b",
    re.IGNORECASE,
)


def fragments(quote):
    start = 0
    for separator in SEPARATOR.finditer(quote):
        text = quote[start : separator.start()]
        if text.strip():
            left = len(text) - len(text.lstrip())
            yield start + left, text.strip()
        start = separator.end()
    text = quote[start:]
    if text.strip():
        yield start + len(text) - len(text.lstrip()), text.strip()


def supporting_refs(event, fact, relative_start, text):
    refs = []
    for source in sorted(event.source_refs, key=lambda x: x.news_version_id):
        if not any(item == fact for item in source.evidence):
            continue
        start = fact.start + relative_start
        end = start + len(text)
        original = getattr(source.source, fact.field)
        if original[start:end] != text:
            raise ValueError("derived_quote_mismatch")
        ref_id = fingerprint(
            [source.news_version_id, source.input_hash, fact.field, start, end, text]
        )
        refs.append(
            EvidenceReference(
                ref_id=ref_id,
                news_version_id=source.news_version_id,
                source_input_hash=source.input_hash,
                source_id=source.source.source_id,
                url=source.source.url,
                published_at=source.source.published_at,
                date_guessed=source.source.date_guessed,
                field=fact.field,
                start=start,
                end=end,
                quote=text,
            )
        )
    return refs


def discover(event: CorpusEvent) -> DiscoveryResult:
    input_hash = event.input_fingerprint()
    artifact_id = fingerprint(
        ["event-discovery/1", RULES_VERSION, RULES_FINGERPRINT, input_hash]
    )
    hypotheses = []
    reasons = set()
    conflicts = False
    for rule in RULES:
        supports = {}
        directions = set()
        for fact in event.payload.facts:
            for relative_start, text in fragments(fact.quote):
                if text.rstrip('»”" ').endswith("?"):
                    continue
                for direction, action in rule.actions:
                    pattern = re.compile(
                        rf"\b(?:{action}{BRIDGE}{rule.entity}|{rule.entity}{BRIDGE}{action})\b",
                        re.IGNORECASE,
                    )
                    match = pattern.search(text)
                    if not match:
                        continue
                    # Match may begin at the entity; check negation directly before each action.
                    action_matches = list(
                        re.finditer(
                            action, text[match.start() : match.end()], re.IGNORECASE
                        )
                    )
                    if any(
                        NEGATION.search(
                            text[
                                max(0, match.start() + m.start() - 35) : match.start()
                                + m.start()
                            ]
                        )
                        for m in action_matches
                    ):
                        reasons.add("negated_trigger_not_used")
                        continue
                    if event.payload.modality in {"opinion", "uncertain"}:
                        conflicts = True
                        reasons.add("non_factual_modality_requires_review")
                        continue
                    if event.payload.modality == "occurred" and HYPOTHETICAL.search(
                        text
                    ):
                        conflicts = True
                        reasons.add("occurred_conflicts_with_hypothetical_quote")
                        continue
                    if direction in {
                        "increase",
                        "decrease",
                        "unchanged",
                    } and WITHDRAWAL.search(text):
                        conflicts = True
                        reasons.add("withdrawn_or_corrected_trigger_requires_review")
                        continue
                    directions.add(direction)
                    for ref in supporting_refs(event, fact, relative_start, text):
                        supports[ref.ref_id] = ref
        if not supports:
            continue
        if len(directions) != 1:
            conflicts = True
            reasons.add("multiple_trigger_directions_require_review")
            continue
        direction = next(iter(directions))
        gaps = list(event.payload.uncertainty)
        if any(ref.date_guessed for ref in supports.values()):
            gaps.append(
                "Дата публикации предположительная; она не используется как дата события или вступления меры в силу."
            )
        if direction == "unchanged":
            gaps.append(
                "Сохранение ставки не доказывает нового роста или снижения расходов/доходов компании."
            )
        if event.payload.modality in {"proposed", "forecast"}:
            gaps.append(
                "Проект или прогноз не является вступившей в силу мерой; канал рассматривается сценарно."
            )
        hypothesis_id = fingerprint(
            [event.event_id, event.event_version, rule.id, rule.channel, direction]
        )
        hypotheses.append(
            Hypothesis(
                hypothesis_id=hypothesis_id,
                event_id=event.event_id,
                event_version=event.event_version,
                channel=rule.channel,
                rule_id=rule.id,
                rule_version=rule.id.rsplit("/", 1)[-1],
                provenance=[
                    MechanismOrigin(
                        kind="rule", algorithm_version=RULES_VERSION, rule_id=rule.id
                    )
                ],
                event_modality=event.payload.modality,
                trigger_direction=direction,
                causal_chain=[
                    rule.mechanism[0].replace("Изменение", "Сохранение")
                    if direction == "unchanged"
                    else ("Сценарий: " + rule.mechanism[0])
                    if event.payload.modality in {"proposed", "forecast"}
                    else rule.mechanism[0],
                    *rule.mechanism[1:],
                ],
                target_features=list(rule.target_features),
                applicability_conditions=[
                    Condition(code=k, description=v) for k, v in rule.applicability
                ],
                realization_conditions=[
                    Condition(code=k, description=v) for k, v in rule.realization
                ],
                possible_exclusions=list(rule.exclusions),
                information_gaps=list(dict.fromkeys(gaps)),
                evidence=sorted(supports.values(), key=lambda r: r.ref_id),
            )
        )
    if conflicts:
        hypotheses = []
        status = "needs_review"
    elif hypotheses:
        status = "hypotheses_ready"
    else:
        status = "no_rule_match"
        reasons.add("no_supported_rule_trigger")
    return DiscoveryResult(
        artifact_id=artifact_id,
        event_id=event.event_id,
        event_version=event.event_version,
        input_fingerprint=input_hash,
        rules_version=RULES_VERSION,
        rules_fingerprint=RULES_FINGERPRINT,
        status=status,
        reasons=sorted(reasons),
        hypotheses=sorted(hypotheses, key=lambda h: h.hypothesis_id),
    )
