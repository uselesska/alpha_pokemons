"""Adapters for the local synthetic fixture registry, without runtime DB access."""

import hashlib
import json
import re
from pathlib import Path

from ml.company_profiles_v1.contracts import RAW_FIELDS, validate
from ml.fulltext_recommendations import features
from ml.fulltext_recommendations.contracts import News
from ml.night_event_corpus.contracts import News as CorpusNews
from ml.semantic_feed_v1.semantic import fingerprint

ADAPTER_VERSION = "gold-benchmark-synthetic/0.2"
COMPANY_PREFIX = 990_000_000_000
SOURCE_ID = "synthetic_fixture"
PROFILE_GAPS = (
    "derived.scale.annual_revenue_numeric",
    "derived.observed_sector_position",
    "derived.group",
    "derived.payments.incoming.all_observed",
    "derived.payments.outgoing.all_observed",
    "derived.person_links",
)


def _sha256(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def adapt_news(row):
    """Keep the original reviewed ID mapping and literal Unicode input."""
    key = row["news_key"]
    if (
        row["dataset"] != "synthetic"
        or row["schema_version"] != "news-fulltext/1"
        or row["source_id"] != SOURCE_ID
        or row["source_news_id"] != key
        or not re.fullmatch(r"S[0-9]{2}", key)
    ):
        raise ValueError("not_a_synthetic_news_fixture")
    if _sha256(row["body"]) != row["body_sha256"]:
        raise ValueError("synthetic_news_body_hash_mismatch")
    token = _sha256(f"radar-gold-v1:{key}")[:12]
    fields = ("title", "body", "published_at", "lang", "text_origin")
    payload = {
        "schema_version": "news-fulltext/1",
        "id": f"{SOURCE_ID}_{token}",
        "source_id": SOURCE_ID,
        "url": f"https://example.invalid/radar-gold/{token}",
        "date_guessed": False,
        "categories": [],
        **{name: row[name] for name in fields},
    }
    news = News.model_validate(payload)
    CorpusNews.model_validate(payload)
    return {
        "adapter_version": ADAPTER_VERSION,
        "synthetic_news_key": key,
        "runtime_news_id": news.id,
        "body_sha256": row["body_sha256"],
        "source_row_fingerprint": fingerprint(row),
        "runtime_news_fingerprint": fingerprint(news.model_dump()),
        "payload": payload,
    }


def _explicit_projection(facts):
    """Recognize only controlled, explicit claims present in the fixture prose."""
    facts = facts.casefold()
    raw = {}
    if re.search(r"без кредитов|нет кредитов", facts):
        raw["CL_PRODUCT_LOA_MARK"] = "0"
    elif re.search(
        r"плавающий кредит|кредит (?:фиксированный|плавающий)|привлекает кредит", facts
    ):
        raw["CL_PRODUCT_LOA_MARK"] = "1"
    if re.search(r"без кредитов, депозитов|нет кредитов и депозитов", facts):
        raw["CL_PRODUCT_DEP_MARK"] = "0"
    countries = re.findall(
        r"(?:импортирует .+? из (чили|китая)|экспортирует .+? в (турцию))", facts
    )
    country_names = {"чили": "Чили", "китая": "Китай", "турцию": "Турция"}
    trade = sorted(
        {country_names[part] for match in countries for part in match if part}
    )
    if trade:
        raw.update({"FTS_FLAG": "1", "FTS_COUNTRY_NAME": ", ".join(trade)})
    elif "не импортирует и не экспортирует" in facts or re.search(
        r"\bнет [^;]*импорта или экспорта\b", facts
    ):
        raw["FTS_FLAG"] = "0"
    # Discovery checks presence of a workforce observation in this string field.
    # Copy the explicit count for this adapter only; it is not an official grade.
    worker_count = re.search(r"\b(\d+) сотрудников в рф\b", facts)
    if worker_count:
        raw["AMOUNT_WORKERS_FNS_GRADATION"] = worker_count[1]
    return raw, trade


def adapt_company(row):
    key = row["company_id"]
    if row["scope"] != "synthetic_controlled" or not re.fullmatch(r"S_[A-H]", key):
        raise ValueError("not_a_synthetic_company_fixture")
    if not re.fullmatch(r"[a-f0-9]{64}", row["profile_fingerprint"]):
        raise ValueError("invalid_synthetic_source_profile_fingerprint")
    if not re.fullmatch(r"[0-9]{2}(?:\.[0-9]{1,2}){0,2}", row["okved"]):
        raise ValueError("invalid_synthetic_okved")
    if not row["observed_facts"].strip() or not row["activity"].strip():
        raise ValueError("missing_synthetic_observations")
    uid = f"U_{COMPANY_PREFIX + ord(key[-1]) - ord('A') + 1}"
    explicit, countries = _explicit_projection(row["observed_facts"])
    raw = {
        "SYNTHETIC_U": uid,
        "MAINOKVED_CODE": row["okved"],
        "MAINOKVED_NAME": row["activity"],
        **explicit,
    }
    projection = {
        "company_id": uid,
        "raw": raw,
        "derived": {
            "fts": {
                "flag": {"1": True, "0": False}.get(raw.get("FTS_FLAG")),
                "reported_countries": countries,
            }
        },
        "quality": {"raw_id_conflict": False},
    }
    source_fingerprint = fingerprint(row)
    facts = [
        {
            "id": f"profile:{uid}:synthetic:{_sha256(quote)[:16]}",
            "quote": quote,
            "kind": "missing_evidence"
            if quote.casefold().startswith("сведения ")
            and quote.casefold().endswith("отсутствуют.")
            else "observation",
            "source": {
                "source_row_fingerprint": source_fingerprint,
                "field": "observed_facts",
            },
        }
        for quote in dict.fromkeys(
            part.strip() for part in row["observed_facts"].split(";")
        )
        if quote
    ]
    return {
        "adapter_version": ADAPTER_VERSION,
        "synthetic_company_id": key,
        "runtime_company_id": uid,
        "source_profile_fingerprint": row["profile_fingerprint"],
        "source_row_fingerprint": source_fingerprint,
        "runtime_projection": projection,
        "profile_projection_fingerprint": fingerprint(
            {
                "adapter_version": ADAPTER_VERSION,
                "source": source_fingerprint,
                "projection": projection,
            }
        ),
        "synthetic_facts": facts,
        "unknown_raw_fields": sorted(set(RAW_FIELDS) - raw.keys()),
        "runtime_profile": None,
        "runtime_profile_blockers": list(PROFILE_GAPS),
    }


def runtime_profile_fingerprint(profile, *, expected_company_id=None):
    """Validate a full profile against the actual profile and Semantic-input contracts."""
    validate(profile)
    if expected_company_id is not None and profile["company_id"] != expected_company_id:
        raise ValueError("runtime_company_identity_mismatch")
    features(profile)
    return fingerprint(profile)


def load_synthetic_registry(directory, *, reserved_company_ids=()):
    """Read only the two allowlisted synthetic input files and reject collisions."""
    directory = Path(directory)
    registries = {}
    for name, adapter, identity, runtime_identity in (
        ("news", adapt_news, "synthetic_news_key", "runtime_news_id"),
        ("companies", adapt_company, "synthetic_company_id", "runtime_company_id"),
    ):
        entries = {}
        used_ids = set(reserved_company_ids) if name == "companies" else set()
        with (directory / f"{name}.jsonl").open(encoding="utf-8") as file:
            for line in file:
                record = adapter(json.loads(line))
                key, uid = record[identity], record[runtime_identity]
                if key in entries or uid in used_ids:
                    raise ValueError("synthetic_registry_identity_collision")
                entries[key] = record
                used_ids.add(uid)
        registries[name] = entries
    return registries
