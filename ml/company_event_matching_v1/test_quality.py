import copy
import json
from pathlib import Path

import httpx
import pytest

from ml.business_analysis_v1.engine import build_context
from ml.business_analysis_v1.evidence import relevant_context, upgrade_context
from ml.news_events_v1.contracts import NewsEvent
from ml.news_events_v1.pipeline import baseline, read_snapshot

from .matching import load_profiles, rank
from .quality import decide


@pytest.fixture(scope="module")
def corpus():
    news, _ = read_snapshot(Path("data/news-snapshot/news.jsonl"))
    news = {n.id: n for n in news}
    events = [
        NewsEvent.model_validate(e)
        for e in json.loads(
            Path(__file__)
            .with_name("ml042")
            .joinpath("fixtures.json")
            .read_text(encoding="utf-8")
        )["events"]
    ]
    profiles = load_profiles(
        Path("ml/company_profiles_v1/results/company_profiles.jsonl")
    )
    return news, {e.news_id: e for e in events}, {p["company_id"]: p for p in profiles}


@pytest.mark.parametrize(
    "nid,uid,expected",
    [
        ("lenta_economics_73c300cef5a0", "U_19717", "thematic"),
        ("vedomosti_economics_c2b3109dc4bd", "U_102920", "conditional"),
        ("vedomosti_economics_c2b3109dc4bd", "U_111822", "thematic"),
        ("prime_a561f7468df2", "U_111822", "thematic"),
        ("lenta_economics_0e70e42511ad", "U_27148", "thematic"),
        ("vedomosti_economics_3e4996ab3495", "U_111822", "thematic"),
        ("lenta_economics_f3f87595fbc2", "U_19717", "thematic"),
    ],
)
def test_real_positive_and_negative_pairs(corpus, monkeypatch, nid, uid, expected):
    monkeypatch.setattr(httpx.Client, "post", lambda *a, **k: pytest.fail("offline"))
    news, events, profiles = corpus
    d = decide(profiles[uid], events[nid], news[nid])
    assert d["level"] == expected
    assert d["accepted"] == (expected == "conditional")
    assert (
        bool(rank(profiles[uid], [events[nid]], news, version="economic/2"))
        == d["accepted"]
    )
    assert d["reason_codes"] and d["missing_conditions"]
    for f in d["company_evidence"]:
        assert f["source_ref"] == f"profile:{uid}:{f['path']}"
        assert f["evidence"]["column"] == f["path"].split(".")[-1]


def test_oil_requires_commodity_exposure(corpus):
    news, events, profiles = corpus
    event = next(
        e
        for e in events.values()
        if e.event_type == "commodity_prices" and "oil" in e.commodities
    )
    d = decide(profiles["U_111822"], event, news[event.news_id])
    assert not d["accepted"] and d["reason_codes"] == ["commodity_exposure_unconfirmed"]


def test_identity_evidence_and_raw_flags_fail_closed(corpus):
    news, events, profiles = corpus
    nid = "lenta_economics_73c300cef5a0"
    p = copy.deepcopy(profiles["U_19717"])
    p["raw"]["SYNTHETIC_U"] = "U_111822"
    with pytest.raises(ValueError, match="identity"):
        decide(p, events[nid], news[nid])
    p = copy.deepcopy(profiles["U_19717"])
    for f in ["CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK", "CL_PRODUCT_DEP_MARK"]:
        p["raw"][f] = "0"
    assert not decide(p, events[nid], news[nid])["accepted"]
    event = copy.deepcopy(events[nid])
    event.tag_evidence[0].quote = "absent"
    with pytest.raises(ValueError, match="evidence"):
        decide(profiles["U_19717"], event, news[nid])


def test_order_clusters_and_modality(corpus):
    news, events, profiles = corpus
    p = profiles["U_19717"]
    chosen = [events["vedomosti_economics_c2b3109dc4bd"]] * 2
    assert rank(p, chosen, news, version="economic/2") == rank(
        p, list(reversed(chosen)), news, version="economic/2"
    )
    cards = rank(
        p, chosen, news, {e.news_id: "cluster" for e in chosen}, version="economic/2"
    )
    assert len(cards) == 1
    assert cards[0]["assertion_status"] == chosen[0].assertion_status
    assert cards[0]["verification_status"] == "review_required"


def test_review_packet_is_blind_and_covers_regressions(corpus):
    directory = Path(__file__).with_name("ml042")
    packet = json.loads((directory / "review-packet.json").read_text("utf-8"))["pairs"]
    key = json.loads((directory / "review-key.json").read_text("utf-8"))["pairs"]
    fixtures = json.loads((directory / "fixtures.json").read_text("utf-8"))
    assert 40 <= len(packet) <= 60
    assert len({p["case_id"] for p in packet}) == len(packet)
    assert {p["case_id"] for p in packet} == {p["case_id"] for p in key}
    identities = {(p["news_id"], p["company_id"]) for p in packet}
    assert all((c["news_id"], c["company_id"]) in identities for c in fixtures["cases"])
    for p in packet:
        assert p["human_decision"] is None and p["reviewer"] is None
        assert (
            not {"automatic_decision", "baseline_accepted", "decision", "level"}
            & p.keys()
        )
        assert all(f["rule"] == "review_context" for f in p["company_evidence"])
        assert p["event"]["facts"] and p["company_evidence"]


@pytest.mark.parametrize(
    "title,accepted",
    [
        ("Банк России снизил ключевую ставку", True),
        ("ЦБ Казахстана снизил ключевую ставку", False),
        ("В России обсуждают: ЦБ Казахстана снизил ключевую ставку", False),
        ("Центробанк снизил ключевую ставку", False),
    ],
)
def test_constructed_rate_scope_boundary(corpus, title, accepted):
    news, _, profiles = corpus
    source = news["lenta_economics_73c300cef5a0"].model_copy(update={"title": title})
    event = baseline(source)
    d = decide(profiles["U_19717"], event, source)
    assert d["accepted"] == accepted
    if accepted:
        assert "Actual balance or planned transaction" in d["missing_conditions"]


def test_conditional_unknowns_reach_analyst_context(corpus):
    news, events, profiles = corpus
    nid = "vedomosti_economics_c2b3109dc4bd"
    p = profiles["U_102920"]
    d = decide(p, events[nid], news[nid])
    context = build_context(news[nid], events[nid], d["candidate"], p, "cfo")
    assert set(d["missing_conditions"]) <= set(context.data_gaps)
    assert context.hypotheses == [d["economic_bridge"]]
    active = relevant_context(upgrade_context(context))
    assert set(d["missing_conditions"]) <= {g.explanation for g in active.gaps}
