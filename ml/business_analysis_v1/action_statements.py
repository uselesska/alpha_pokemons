"""Turn a question for analysis into a check, preserving its scope and conditions."""

import re

_INFINITIVE = re.compile(
    r"^(?:проверить|подтвердить|уточнить|определить|оценить|сопоставить|сверить|"
    r"пересчитать|отслеживать|подготовить|провести|рассмотреть|запросить|"
    r"выяснить|обновить|протестировать|сравнить|пересмотреть|собрать|"
    r"проанализировать|проследить|изучить|организовать|отметить|перепроверить|"
    r"назначить|мониторить|получить|внедрить|согласовать|исключить|попросить|"
    r"отследить|скорректировать|уведомить)\b",
    re.IGNORECASE,
)
_IMPERATIVE = re.compile(
    r"^(?:"
    r"проверьте|подтвердите|уточните|определите|оцените|сверьте|"
    r"пересчитайте|подготовьте|запросите|сравните|пересмотрите|проведите)\b",
    re.IGNORECASE,
)
_QUESTION_WORD = re.compile(
    r"^(?:како[йе]|какая|какие|каким|какую|каких|каких-либо|какова|каково|каковы|"
    r"каков|как|насколько|сколько|где|когда|кто|что|чем|почему|"
    r"(?:при|в|для|на|по|из|до) как\w+)\b",
    re.IGNORECASE,
)
_POLAR = re.compile(r"^[а-яё-]+(?: [а-яё-]+){0,2} ли\b", re.IGNORECASE)
_MODAL = re.compile(r"^(?:стоит|следует|нужно|надо|необходимо) ли\s+(.+)$", re.IGNORECASE)
_DIRECT_MODAL = re.compile(r"^(?:стоит|следует|нужно|надо|необходимо)\s+(.+)$", re.IGNORECASE)


def _instruction(text):
    if _INFINITIVE.match(text) or _IMPERATIVE.match(text):
        return text, "infinitive"
    modal = _MODAL.fullmatch(text)
    if modal and _INFINITIVE.match(modal[1]):
        return f"стоит {modal[1]}", "modal"
    direct_modal = _DIRECT_MODAL.fullmatch(text)
    if direct_modal and _INFINITIVE.match(direct_modal[1]):
        return text, "modal"
    if _QUESTION_WORD.match(text) or _POLAR.match(text):
        return f"уточнить, {text[0].lower()}{text[1:]}", "check"
    return None, "unclassified"


def action_statement(text):
    """Return (statement, rule), or keep an unclassified question for manual review."""
    text = text.strip().rstrip(" ?!.")
    if not text or "?" in text or "\n" in text:
        return None, "unclassified"
    prefix = ""
    statement, rule = _instruction(text)
    if statement is None and text.lower().startswith(("если ", "при ")):
        for boundary in re.finditer(r"(?:,| —| –)\s+", text):
            statement, rule = _instruction(text[boundary.end():])
            if statement is not None:
                prefix = text[:boundary.end()]
                break
        if statement is None and text.lower().startswith("при "):
            for boundary in re.finditer(r"\s+", text):
                statement, rule = _instruction(text[boundary.end():])
                if statement is not None:
                    prefix = text[:boundary.end()]
                    break
    if statement is None:
        return None, rule
    if prefix:
        statement = prefix + statement[0].lower() + statement[1:]
    statement = statement[0].upper() + statement[1:] + "."
    return (statement, rule) if len(statement) <= 1000 else (None, "unclassified")


def prepare_actions(draft):
    """Support old Analyst outputs without changing their evidence IDs."""
    actions = []
    for action in draft.actions:
        if action.status == "question":
            text, _ = action_statement(action.text)
            if text is not None:
                action = action.model_copy(update={"text": text, "status": "action"})
        actions.append(action)
    return draft.model_copy(update={"actions": actions})
