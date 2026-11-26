"""Opt-in reviewed transcriptions; legacy evidence remains unchanged."""

import calendar
import json
import re
from datetime import date
from pathlib import Path

from ml.business_analysis_v1.contracts import Evidence

from . import ROOT, STORAGE_V2, TOPICS, VERSION_V2, sha256


def terms(text):
    # Reviewed subject families guard precision; short prefixes cover common inflections.
    return {
        word[:5]
        for word in re.findall(r"[а-яёa-z]{3,}", text.casefold())
        if word not in {"что", "это", "при", "для", "как", "его", "или", "год", "лет"}
    }


# Topics named in the facts themselves, whatever type the extractor chose: a
# duty-and-rouble news typed as regulation is still about the rouble and imports.
TEXT_TOPICS = (
    (r"ключев\w*\s+ставк", {"key_rate"}),
    (r"инфляц", {"inflation"}),
    (r"инфляционн\w*\s+ожидан", {"inflation_expectations"}),
    (
        r"курс\w*\s+(?:рубл|доллар|валют)|\bрубл\w*\s+(?:укреп|ослаб)|\bдоллар",
        {"rub_usd"},
    ),
    (r"\bимпорт|\bввоз|\bпошлин", {"imports"}),
    (r"\bэкспорт|\bвывоз", {"exports"}),
    (r"\bмрот\b|зарплат|оплат\w*\s+труда", {"wages"}),
    (r"рын\w*\s+труда|безработ|дефицит\w*\s+кадр", {"labour_market"}),
    (
        r"корпоративн\w*\s+кредит|кредитовани\w*\s+(?:бизнес|компан|предприят)",
        {"corporate_credit"},
    ),
    (r"потребительск\w*\s+(?:кредит|спрос)", {"consumer_credit", "consumer_demand"}),
    (r"розничн\w*\s+(?:продаж|торговл)|ритейл", {"retail"}),
    (r"автомобил|авторын", {"auto"}),
    (r"золот|драгметалл", {"gold", "precious_metals"}),
    (r"бензин|топлив|дизел", {"fuel_prices"}),
    (r"\bсталь|\bстали\b|сталел|металлург", {"steel", "metals"}),
    (r"облигац|\bофз\b", {"bonds", "ofz"}),
    (r"\bввп\b|промпроизвод", {"gdp", "industry"}),
    (r"дивиденд", {"dividends"}),
    (r"бюджет\w*\s+(?:дефицит|расход|доход)|федеральн\w*\s+бюджет", {"budget"}),
)


def topics_for(event, query):
    """(topics implied by the event type, all topics incl. those named in facts)."""
    typed = event_topics(event, query)
    return typed, typed | text_topics(query)


def required_overlap(typed, excerpt_topics):
    """A topic found only in the text needs two shared words, not one."""
    return 1 if typed.intersection(excerpt_topics) else 2


def text_topics(query):
    found = set()
    for pattern, family in TEXT_TOPICS:
        if re.search(pattern, query, re.IGNORECASE):
            found.update(family)
    return found


def event_topics(event, query):
    topics = set(TOPICS.get(event["event_type"], set()))
    if event["event_type"] == "commodity_prices":
        topics = set()
        for pattern, family in (
            (r"золот|gold|драгметалл|precious", {"gold", "precious_metals"}),
            (r"бензин|топлив|дизел|fuel|gasoline", {"fuel_prices"}),
            (r"сталь|стали|сталел|steel", {"steel"}),
        ):
            if re.search(pattern, query, re.IGNORECASE):
                topics.update(family)
    if event["event_type"] in {"corporate", "other", "key_rate"}:
        if re.search(r"облигац|\bофз\b|bond", query, re.IGNORECASE):
            topics.update({"bonds", "ofz"})
        if re.search(
            r"\bввп\b|\bgdp\b|промпроизвод|промышленн|рост\w* экономик",
            query,
            re.IGNORECASE,
        ):
            topics.update({"gdp", "industry"})
    return topics


def retrieve(event, published_at, *, storage=STORAGE_V2, source_dir=None, catalog=None):
    storage = Path(storage)
    reviews = storage / "reviewed.json"
    if not reviews.exists():
        return []
    source_dir = Path(source_dir or ROOT / "data/alfa-research")
    catalog = catalog or json.loads(
        (source_dir / "catalog.json").read_text(encoding="utf-8")
    )
    metadata = {item["id"]: item for item in catalog["items"]}
    record = json.loads(reviews.read_text(encoding="utf-8"))
    if record["schema_version"] != VERSION_V2:
        raise ValueError("unsupported_bank_review_version")
    query = " ".join(f["quote"] for f in event["facts"]) + " " + event["subject"]
    typed, topics = topics_for(event, query)
    candidates = []
    for excerpt in record["excerpts"]:
        meta = metadata[excerpt["document_id"]]
        if not set(excerpt["topics"]) <= set(meta["topics"]) or not excerpt["topics"]:
            raise ValueError("bank_excerpt_topics_mismatch")
        if not topics.intersection(excerpt["topics"]) or meta["stale"]:
            continue
        available = meta["date"]
        if len(available) == 7:
            available += (
                f"-{calendar.monthrange(int(available[:4]), int(available[5:]))[1]:02d}"
            )
        if date.fromisoformat(available) > date.fromisoformat(published_at[:10]):
            continue
        page = excerpt["page"]
        if type(page) is not int or not 1 <= page <= meta["pages"]:
            raise ValueError("bank_provenance_mismatch")
        stem = f"{meta['id']}-p{page}"
        transcription = storage / (stem + ".reviewed.txt")
        ocr = storage / (stem + ".ocr.txt")
        image = storage / (stem + ".png")
        quote = excerpt["quote"]
        kind = {
            "opinion": "bank_opinion",
            "forecast": "bank_forecast",
            "occurred": "reported_macro_fact",
        }.get(excerpt["assertion_status"])
        if (
            excerpt.get("review_method") != "visual_original"
            or excerpt["date"] != meta["date"]
            or excerpt["page_count"] != meta["pages"]
            or excerpt["sha256"] != sha256(source_dir / meta["file"])
            or excerpt["transcription_sha256"] != sha256(transcription)
            or excerpt["ocr_sha256"] != sha256(ocr)
            or excerpt["image_sha256"] != sha256(image)
            or not isinstance(quote, str)
            or not quote.strip()
            or len(quote) > 1000
            or quote not in transcription.read_text(encoding="utf-8")
            or kind is None
            or excerpt["source_kind"] != kind
        ):
            raise ValueError("bank_provenance_mismatch")
        # A topic found only in the text, not implied by the event type, needs
        # a stronger wording match before the excerpt counts as applicable.
        need = required_overlap(typed, excerpt["topics"])
        candidates.append((available, excerpt, meta, need))
    newest = {}
    for available, excerpt, _, _ in candidates:
        newest[excerpt["claim_key"]] = max(
            available, newest.get(excerpt["claim_key"], "")
        )
    matches = []
    for available, excerpt, meta, need in candidates:
        if available != newest[excerpt["claim_key"]]:
            continue
        overlap = len(terms(query).intersection(terms(excerpt["quote"])))
        if overlap < need:
            continue
        ref = f"alfa:{meta['id']}#p{excerpt['page']}"
        evidence = Evidence(
            id=ref,
            kind="bank",
            text=excerpt["quote"],
            assertion_status=excerpt["assertion_status"],
            source={
                "ref": ref,
                "document_id": meta["id"],
                "file": meta["file"],
                "page": excerpt["page"],
                "date": meta["date"],
                "date_precision": "month" if len(meta["date"]) == 7 else "day",
                "sha256": excerpt["sha256"],
                "page_text_sha256": excerpt["transcription_sha256"],
                "image_sha256": excerpt["image_sha256"],
                "original_ocr_sha256": excerpt["ocr_sha256"],
                "context_version": VERSION_V2,
                "historical": True,
                "stale": False,
                "source_kind": excerpt["source_kind"],
                "claim_key": excerpt["claim_key"],
                "review_method": "AI-assisted visual original-page comparison; not independent human review",
                "interpretation": "Historical source-date view; not current forecast, news fact or company exposure.",
            },
        )
        matches.append((overlap, available, evidence))
    result, seen = [], set()
    for _, _, evidence in sorted(
        matches, key=lambda item: (item[0], item[1]), reverse=True
    ):
        if evidence.id not in seen:
            result.append(evidence)
            seen.add(evidence.id)
        if len(result) == 2:
            break
    return result
