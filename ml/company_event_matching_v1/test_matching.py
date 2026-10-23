import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

import pytest

from ml.company_event_matching_v1.__main__ import main
from ml.company_event_matching_v1.matching import load_profiles, rank, read_events
from ml.news_events_v1.contracts import Extraction, Fact, Processing
from ml.news_events_v1.pipeline import assemble, baseline, read_snapshot, to_annotation


@pytest.fixture
def data():
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    return profiles, news


def test_missing_abstention_and_source_validation(data):
    profiles, news = data
    p = deepcopy(profiles[0])
    p["derived"]["products"] = dict.fromkeys(p["derived"]["products"])
    p["raw"]["REGION"] = p["raw"]["CITY"] = ""
    p["raw"]["AMOUNT_WORKERS_FNS_GRADATION"] = ""
    p["raw"]["AMOUNT_WORKERS_SPARK_GRADATION"] = ""
    item = next(
        n for n in news if "ключев" in n.title.lower() and "ставк" in n.title.lower()
    )
    event = baseline(item)
    assert rank(p, [event], {item.id: item}) == []
    abstention = assemble(
        item,
        Extraction(
            status="insufficient_data",
            event_type="unknown",
            assertion_status="uncertain",
            summary=None,
            facts=[],
            information_gaps=["missing"],
        ),
        Processing(model="saved", prompt_version="test", date_guessed=False),
    )
    assert rank(profiles[0], [abstention], {item.id: item}) == []
    event.url = "https://wrong.example"
    with pytest.raises(ValueError, match="source mismatch"):
        rank(p, [event], {item.id: item})


def test_trade_regions_okved_and_sources(data, tmp_path):
    profiles, news = data
    p = deepcopy(profiles[0])
    item = news[0].model_copy(
        update={"title": "Санкции США затронули Москву", "lead": ""}
    )
    event = assemble(
        item,
        Extraction(
            status="ok",
            event_type="sanctions",
            assertion_status="occurred",
            summary=item.title,
            facts=[Fact(quote=item.title, field="title", assertion_status="occurred")],
            information_gaps=[],
        ),
        Processing(model="saved-model", prompt_version="test", date_guessed=False),
    )
    p["derived"]["fts"] = {"flag": True, "reported_countries": ["США"]}
    p["raw"]["FTS_FLAG"] = "1"
    p["raw"]["FTS_COUNTRY_NAME"] = "США"
    p["raw"]["CITY"] = "Москва"
    event.okved_classes = [p["derived"]["industry"]["okved_division"]]
    path = tmp_path / "annotations.jsonl"
    path.write_text(
        json.dumps(to_annotation(event), ensure_ascii=False), encoding="utf-8"
    )
    cards = rank(p, read_events(path, {item.id: item}), {item.id: item})
    refs = {f["path"] for f in cards[0]["matched_features"]}
    assert {
        "raw.FTS_FLAG",
        "raw.FTS_COUNTRY_NAME",
        "raw.CITY",
        "raw.MAINOKVED_CODE",
    } <= refs
    assert all(f["evidence"] for f in cards[0]["matched_features"])
    assert cards[0]["provenance"] == "saved_extraction"
    event.event_type = "other"
    assert not any(
        f["path"] == "raw.CITY"
        for f in rank(p, [event], {item.id: item})[0]["matched_features"]
    )
    event.event_type = "sanctions"
    assert "неизвестны" in cards[0]["hypothesis"]
    assert "alfa_view" not in cards[0]
    p["derived"]["fts"]["reported_countries"] = ["ТУРЦИЯ"]
    assert not any(
        f["path"].startswith("raw.FTS")
        for f in rank(p, [event], {item.id: item})[0]["matched_features"]
    )
    event.tag_evidence[0].quote = "absent"
    with pytest.raises(ValueError, match="tag evidence"):
        rank(p, [event], {item.id: item})


def test_ranking_clusters_and_exports(data, tmp_path):
    profiles, news = data
    p = next(
        p for p in profiles if p["derived"]["products"]["CL_PRODUCT_LOA_MARK"] is True
    )
    items = [
        n for n in news if "ключев" in n.title.lower() and "ставк" in n.title.lower()
    ][:2]
    events = [baseline(n) for n in items]
    by_id = {n.id: n for n in items}
    assert rank(p, events, by_id) == rank(p, list(reversed(events)), by_id)
    assert len(rank(p, events, by_id, {n.id: "go-cluster" for n in items})) == 1
    output = Path("ml/.scratch/ne07/test-export") / uuid4().hex
    main(["--company-id", p["company_id"], "--baseline", "--output", str(output)])
    cards = [
        json.loads(s)
        for s in (output / "candidates.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert cards
    assert cards[0]["title"] in (output / "report.md").read_text(encoding="utf-8")
    assert json.loads((output / "metrics.json").read_text())["profiles"] == 115
    with pytest.raises(SystemExit):
        main(["--company-id", p["company_id"], "--baseline", "--output", str(tmp_path)])


def test_real_profiles_and_rate_candidate():
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    assert len(profiles) == 115
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    item = next(
        n for n in news if "ключев" in n.title.lower() and "ставк" in n.title.lower()
    )
    profile = next(
        p for p in profiles if p["derived"]["products"]["CL_PRODUCT_LOA_MARK"] is True
    )
    cards = rank(profile, [baseline(item)] * 2, {item.id: item})
    assert len(cards) == 1
    assert cards[0]["provenance"] == "offline_baseline"
    assert cards[0]["verification_status"] == "review_required"
    assert cards[0]["sources"][0]["url"] == item.url
    assert any(
        f["path"] == "raw.CL_PRODUCT_LOA_MARK" for f in cards[0]["matched_features"]
    )


@pytest.mark.parametrize("quote", ["", " "])
def test_reject_blank_tag_evidence(data, quote):
    profiles, news = data
    item = next(
        n for n in news if "ключев" in n.title.lower() and "ставк" in n.title.lower()
    )
    event = baseline(item)
    event.tag_evidence[0].quote = quote
    with pytest.raises(ValueError, match="tag evidence"):
        rank(profiles[0], [event], {item.id: item})


@pytest.mark.parametrize(
    "field,value", [("news_id", "wrong"), ("model", "wrong"), ("facts", [])]
)
def test_reject_annotation_payload_conflict(data, tmp_path, field, value):
    _, news = data
    item = news[0]
    row = to_annotation(baseline(item))
    row[field] = value
    path = tmp_path / "conflict.jsonl"
    path.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="annotation payload mismatch"):
        read_events(path, {item.id: item})


def test_annotation_storage_metadata_is_not_event_payload(data, tmp_path):
    _, news = data
    item = news[0]
    row = to_annotation(baseline(item))
    row.update(severity=2, embedding=[0.1], embedding_model="test")
    path = tmp_path / "enriched.jsonl"
    path.write_text(json.dumps(row), encoding="utf-8")
    assert read_events(path, {item.id: item}) == [baseline(item)]
