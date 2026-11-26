import hashlib
import json

import pytest

from ml.eval.discovery_v3.rules import score_event
from ml.eval.gold_benchmark_v02.synthetic import (
    adapt_company,
    adapt_news,
    load_synthetic_registry,
    runtime_profile_fingerprint,
)


def news_source(body="Банк России сохранил ключевую ставку на 14%."):
    return {
        "dataset": "synthetic",
        "schema_version": "news-fulltext/1",
        "source_id": "synthetic_fixture",
        "source_news_id": "S01",
        "news_key": "S01",
        "title": "Ставка",
        "body": body,
        "body_sha256": hashlib.sha256(body.encode()).hexdigest(),
        "published_at": "2026-11-25T00:00:00Z",
        "lang": "ru",
        "text_origin": "article",
    }


def source_company(key="S_A", facts="Плавающий кредит; 120 сотрудников в РФ."):
    return {
        "scope": "synthetic_controlled",
        "company_id": key,
        "profile_fingerprint": "1" * 64,
        "activity": "Строительство",
        "okved": "41.20",
        "observed_facts": facts,
    }


def test_news_preserves_reviewed_identity_and_unicode_offsets():
    row = news_source()
    result = adapt_news(row)
    assert result["runtime_news_id"] == "synthetic_fixture_f28a0e60eded"
    assert result["payload"]["body"] == row["body"]
    assert result["payload"]["body"][0:11] == "Банк России"
    assert result["runtime_news_fingerprint"] != result["source_row_fingerprint"]
    with pytest.raises(ValueError, match="body_hash_mismatch"):
        adapt_news({**row, "body": row["body"] + " "})


def test_projection_keeps_unknowns_and_does_not_claim_full_runtime_contract():
    source = source_company(
        "S_H", "Известен только основной ОКВЭД; сведения о кредитах отсутствуют."
    )
    result = adapt_company(source)
    assert result["runtime_company_id"] == "U_990000000008"
    assert "CL_PRODUCT_LOA_MARK" not in result["runtime_projection"]["raw"]
    assert result["runtime_projection"]["derived"]["fts"]["flag"] is None
    assert "CL_PRODUCT_LOA_MARK" in result["unknown_raw_fields"]
    assert result["synthetic_facts"][1]["kind"] == "missing_evidence"
    assert result["runtime_profile"] is None
    assert "derived.scale.annual_revenue_numeric" in result["runtime_profile_blockers"]
    with pytest.raises(ValueError):
        runtime_profile_fingerprint(result["runtime_projection"])
    revised = adapt_company(
        {**source, "observed_facts": source["observed_facts"] + " "}
    )
    assert revised["runtime_company_id"] == result["runtime_company_id"]
    assert (
        revised["profile_projection_fingerprint"]
        != result["profile_projection_fingerprint"]
    )


def test_projection_uses_only_explicit_controlled_trade_and_credit_facts():
    source = source_company(
        "S_B", "Импортирует рыбу из Чили; кредит фиксированный; 40 сотрудников в РФ."
    )
    converted = adapt_company(source)["runtime_projection"]
    assert converted["raw"]["CL_PRODUCT_LOA_MARK"] == "1"
    assert converted["derived"]["fts"]["reported_countries"] == ["Чили"]
    assert converted["raw"]["AMOUNT_WORKERS_FNS_GRADATION"] == "40"
    assert "CL_PRODUCT_DEP_MARK" not in converted["raw"]


def test_real_discovery_accepts_synthetic_event_and_projected_company():
    news = adapt_news(news_source())["payload"]
    profile = adapt_company(source_company())["runtime_projection"]
    event = {
        "event_id": f"{news['id']}:abc",
        "status": "ok",
        "event_type": "key_rate",
        "assertion_status": "occurred",
        "facts": [
            {
                "field": "body",
                "quote": news["body"],
                "start": 0,
                "end": len(news["body"]),
                "assertion_status": "occurred",
            }
        ],
    }
    discovery = score_event(news, event, profile)
    assert discovery["route"] == "high"
    assert "observed_financing_product" in discovery["reasons"]


def test_registry_rejects_duplicate_and_reserved_runtime_identity(tmp_path):
    companies = tmp_path / "companies.jsonl"
    companies.write_text(json.dumps(source_company()) + "\n", encoding="utf-8")
    (tmp_path / "news.jsonl").write_text(
        json.dumps(news_source()) + "\n", encoding="utf-8"
    )
    assert len(load_synthetic_registry(tmp_path)["companies"]) == 1
    with pytest.raises(ValueError, match="identity_collision"):
        load_synthetic_registry(tmp_path, reserved_company_ids=["U_990000000001"])
    companies.write_text(companies.read_text(encoding="utf-8") * 2, encoding="utf-8")
    with pytest.raises(ValueError, match="identity_collision"):
        load_synthetic_registry(tmp_path)
