"""Local, visually reviewed bank excerpts; OCR alone never becomes evidence."""

import hashlib
import json
import re
from datetime import date
from pathlib import Path

from ml.business_analysis_v1.contracts import Evidence

ROOT = Path(__file__).resolve().parents[2]
STORAGE = ROOT / "ml/.scratch/ml062-research"
VERSION = "alfa-reviewed-context/1"
VERSION_V2 = "alfa-reviewed-context/2"
STORAGE_V2 = ROOT / "ml/.scratch/ml063-research"
TOPICS = {
    "key_rate": {"key_rate", "corporate_credit", "consumer_credit"},
    "inflation": {"inflation", "inflation_expectations", "fuel_prices", "food_prices"},
    "currency": {"rub_usd", "imports", "exports"},
    "commodity_prices": {"gold", "precious_metals", "steel", "metals", "fuel_prices"},
    "labour_market": {"labour_market", "wages"},
    "consumer_demand": {"consumer_demand", "retail", "auto", "consumer_credit"},
}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def retrieve(
    event,
    published_at,
    *,
    storage=STORAGE,
    source_dir=None,
    catalog=None,
    context_version=VERSION,
):
    """Recheck local provenance on every retrieval; return at most two pages.

    Review records are local attestations of original-page visual inspection,
    not model-generated confidence. Unreviewed pages remain search material only.
    """
    if context_version != VERSION:
        if context_version != VERSION_V2:
            raise ValueError("unsupported_bank_review_version")
        from .reviewed_v2 import retrieve as retrieve_v2

        if Path(storage) == STORAGE and not (STORAGE_V2 / "reviewed.json").exists():
            # No private reviewed transcriptions: use the committed excerpts.
            from .curated import retrieve as retrieve_curated

            return retrieve_curated(event, published_at, catalog=catalog)
        return retrieve_v2(
            event,
            published_at,
            storage=STORAGE_V2 if Path(storage) == STORAGE else storage,
            source_dir=source_dir,
            catalog=catalog,
        )
    source_dir = Path(source_dir or ROOT / "data/alfa-research")
    catalog = catalog or json.loads(
        (source_dir / "catalog.json").read_text(encoding="utf-8")
    )
    metadata = {item["id"]: item for item in catalog["items"]}
    storage = Path(storage)
    reviews = storage / "reviewed.json"
    if not reviews.exists():
        return []
    record = json.loads(reviews.read_text(encoding="utf-8"))
    if record["schema_version"] != VERSION:
        raise ValueError("unsupported_bank_review_version")
    query = " ".join(f["quote"] for f in event["facts"]) + " " + event["subject"]
    event_topics = TOPICS.get(event["event_type"], set())
    if event["event_type"] == "commodity_prices":
        event_topics = set()
        for pattern, topics in (
            (r"золот|gold|драгметалл|precious", {"gold", "precious_metals"}),
            (r"бензин|топлив|дизел|fuel|gasoline", {"fuel_prices"}),
            (r"сталь|стали|сталел|steel", {"steel"}),
        ):
            if re.search(pattern, query, re.IGNORECASE):
                event_topics.update(topics)
    # shortcut: exact keywords miss inflections; add stemming when reviewed coverage needs it.
    terms = set(re.findall(r"[а-яёa-z]{4,}", query.casefold()))
    matches = []
    for excerpt in record["excerpts"]:
        meta = metadata[excerpt["document_id"]]
        topics = excerpt["topics"]
        if (
            not isinstance(topics, list)
            or not topics
            or not set(topics) <= set(meta["topics"])
        ):
            raise ValueError("bank_excerpt_topics_mismatch")
        if not event_topics.intersection(topics):
            continue
        # Month-only dates are conservatively available after that month ends.
        document_date = meta["date"]
        if len(document_date) == 7:
            import calendar

            document_date += f"-{calendar.monthrange(int(document_date[:4]), int(document_date[5:]))[1]:02d}"
        if date.fromisoformat(document_date) > date.fromisoformat(published_at[:10]):
            continue
        pages = json.loads(
            (storage / (meta["id"] + ".json")).read_text(encoding="utf-8")
        )
        page = excerpt["page"]
        quote = excerpt["quote"]
        if (
            excerpt.get("review_method") != "visual_original"
            or type(page) is not int
            or not 1 <= page <= meta["pages"]
            or len(pages["pages"]) != meta["pages"]
            or not quote.strip()
            or len(quote) > 1000
            or excerpt["sha256"] != pages["sha256"]
            or sha256(source_dir / meta["file"]) != excerpt["sha256"]
            or sha256(storage / f"{meta['id']}-p{page}.png") != excerpt["image_sha256"]
            or hashlib.sha256(pages["pages"][page - 1].encode("utf-8")).hexdigest()
            != excerpt["page_text_sha256"]
            or quote not in pages["pages"][page - 1]
        ):
            raise ValueError("bank_provenance_mismatch")
        overlap = len(
            terms.intersection(re.findall(r"[а-яёa-z]{4,}", quote.casefold()))
        )
        if not overlap:
            continue
        ref = f"alfa:{meta['id']}#p{page}"
        evidence = Evidence(
            id=ref,
            kind="bank",
            text=quote,
            assertion_status=excerpt["assertion_status"],
            source={
                "ref": ref,
                "document_id": meta["id"],
                "file": meta["file"],
                "page": page,
                "date": meta["date"],
                "sha256": excerpt["sha256"],
                "page_text_sha256": excerpt["page_text_sha256"],
                "image_sha256": excerpt["image_sha256"],
                "context_version": VERSION,
                "historical": True,
                "stale": meta["stale"],
                "interpretation": "Historical bank view as of source date; not a current forecast or company fact.",
            },
        )
        matches.append((meta["date"], overlap, evidence))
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
