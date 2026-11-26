"""event-discovery/4 in the shared stages: scope, fan-out, Semantic and quotas."""

import json
from copy import deepcopy
from threading import Event

from psycopg.types.json import Jsonb

from ml.fulltext_recommendations.test_pipeline import FakeInference
from ml.fulltext_recommendations.test_pipeline import item as item_fixture
from ml.mvp_integration import background, bounded_inference, test_background
from ml.semantic_feed_v1.semantic import fingerprint

common_db = test_background.common_db


def portfolio(item):
    """Three companies: same activity as the news, a borrower elsewhere, neither."""
    same = item.company_profile
    borrower = deepcopy(same)
    borrower["company_id"] = borrower["raw"]["SYNTHETIC_U"] = "U_900001"
    borrower["raw"]["MAINOKVED_CODE"] = "41.20"
    borrower["derived"]["payments"] = {"incoming": None, "outgoing": None}
    stranger = deepcopy(borrower)
    stranger["company_id"] = stranger["raw"]["SYNTHETIC_U"] = "U_900002"
    for field in (
        "CL_PRODUCT_LOA_MARK",
        "CL_PRODUCT_LEA_MARK",
        "CL_PRODUCT_DEP_MARK",
        "FACTORING_MARK",
    ):
        stranger["raw"][field] = "0.0"
    stranger["raw"]["FTS_FLAG"] = "0.0"
    return {p["company_id"]: p for p in (same, borrower, stranger)}


def setup(conn, monkeypatch, *, affected):
    monkeypatch.delenv("ML_DISCOVERY_VERSION", raising=False)
    item = item_fixture.__wrapped__()
    item.pipeline_version = "fulltext-role-alfa/2"
    item.news.body *= 5
    companies = portfolio(item)
    monkeypatch.setattr(background, "profiles", lambda: companies)
    monkeypatch.setattr(background, "failed_sources", lambda: set())
    monkeypatch.setattr(background, "verify_receipts", lambda r: None)
    monkeypatch.setattr(background.time, "monotonic", lambda: 0)
    from ml.fulltext_recommendations import extract

    monkeypatch.setattr(
        background,
        "replay_events",
        lambda saved, news, inference: (
            extract(news, FakeInference(), prepared=True),
            [],
        ),
    )
    calls = []

    class Stub(FakeInference):
        def __init__(self, *args, **kwargs):
            super().__init__()
            self.affected = affected
            self.receipts = []

        def complete(self, body):
            calls.append(body)
            return super().complete(body)

        def close(self):
            pass

    monkeypatch.setattr(bounded_inference, "BoundedInference", Stub)
    conn.execute(
        "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s)",
        (item.news.id, Jsonb(item.news.model_dump())),
    )
    conn.commit()
    return item, companies, calls


def names(calls):
    return [body["response_format"]["json_schema"]["name"] for body in calls]


def pairs(conn):
    return {
        r["company_id"]: r
        for r in conn.execute("SELECT * FROM ml_common_pairs ORDER BY company_id")
    }


def test_pairs_are_registered_after_scope_by_observed_channel(common_db, monkeypatch):
    conn = common_db
    item, _, calls = setup(
        conn,
        monkeypatch,
        affected=[
            {
                "okved": item_fixture.__wrapped__().company_profile["raw"][
                    "MAINOKVED_CODE"
                ][:5],
                "role": "seller",
                "channel": "demand",
                "mechanism": "Если компания продаёт этот товар, меняется спрос.",
                "fact_ids": [0],
            }
        ],
    )
    assert background.register_news(conn) == 1
    assert pairs(conn) == {}  # no text fan-out before events exist
    background.prepare_one(conn, Event())  # extraction
    background.prepare_one(conn, Event())  # scope + fan-out
    assert names(calls) == ["fulltext_event", "event_scope"]
    scope = conn.execute("SELECT status FROM ml_common_scopes").fetchone()
    assert scope["status"] == "ready"
    found = pairs(conn)
    # The borrower is reached only through the rate (macro) and has no active
    # feed, so it is not queued; the stranger has no channel at all.
    assert set(found) == {item.company_id}
    reasons = found[item.company_id]["reasons"]
    assert reasons["discovery_version"] == "event-discovery/4"
    assert reasons["primary"] == "activity" and reasons["macro"] is False
    background.prepare_one(conn, Event())  # Semantic for the registered pair
    assert names(calls)[-1] == "semantic_decision"
    system = calls[-1]["messages"][0]["content"]
    context = json.loads(calls[-1]["messages"][1]["content"])
    assert "event-discovery/4" in system
    assert context["discovery"]["primary"] == "activity"
    assert pairs(conn)[item.company_id]["status"] == "ready"


def test_macro_pairs_only_for_active_feeds(common_db, monkeypatch):
    conn = common_db
    setup(conn, monkeypatch, affected=[])
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role) VALUES('U_900001','cfo')"
    )
    conn.commit()
    background.register_news(conn)
    background.prepare_one(conn, Event())
    background.prepare_one(conn, Event())
    found = pairs(conn)
    assert set(found) == {"U_900001"}
    assert found["U_900001"]["reasons"]["macro"] is True


def test_legacy_pending_pairs_are_retired(common_db, monkeypatch):
    conn = common_db
    item, _, _ = setup(conn, monkeypatch, affected=[])
    version = conn.execute("SELECT id FROM news_input_versions").fetchone()["id"]
    conn.execute(
        """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons)
        VALUES(%s,%s,%s,%s,9,%s)""",
        (
            version,
            background.VERSION,
            item.company_id,
            "x",
            Jsonb(["financing_research"]),
        ),
    )
    background.retire_legacy_pairs(conn)
    assert pairs(conn)[item.company_id]["status"] == "superseded"


def test_one_macro_card_per_context_and_specific_first(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import feed_flow, live_policy

    monkeypatch.setattr(live_policy, "background_open", lambda: True)
    conn.execute("ALTER TABLE recommendation_jobs ADD COLUMN role text")
    conn.execute("DROP TABLE IF EXISTS ml_feed_job_origins")
    conn.execute(
        "CREATE TABLE ml_feed_job_origins(job_id bigint PRIMARY KEY,origin text NOT NULL)"
    )
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role) VALUES(%s,'cfo')",
        (item.company_id,),
    )
    news = item.news.model_dump()
    ids = []
    for n in range(3):
        payload = {
            **news,
            "id": news["source_id"] + f"_00000000000{n}",
            "url": news["url"] + f"/{n}",
        }
        ids.append(
            conn.execute(
                "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s) RETURNING id",
                (payload["id"], Jsonb(payload)),
            ).fetchone()["id"]
        )
    profile_hash = fingerprint(companies[item.company_id])
    for news_id, macro, rank in (
        (ids[0], True, 40),
        (ids[1], True, 45),
        (ids[2], False, 30),
    ):
        conn.execute(
            "INSERT INTO ml_common_news(news_id,version,source_hash,status) VALUES(%s,%s,'x','ready')",
            (news_id, background.VERSION),
        )
        conn.execute(
            """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons,status)
            VALUES(%s,%s,%s,%s,%s,%s,'ready')""",
            (
                news_id,
                background.VERSION,
                item.company_id,
                profile_hash,
                rank,
                Jsonb(
                    {
                        "discovery_version": "event-discovery/4",
                        "macro": macro,
                        "primary": "x",
                        "events": [],
                    }
                ),
            ),
        )
    submitted = []

    def submit(conn, payload, profile, role):
        job = conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('completed',%s,%s,'fulltext-role-alfa/2',%s) RETURNING id",
            (
                next(
                    i for i in ids if payload["url"].endswith("/" + str(ids.index(i)))
                ),
                profile["company_id"],
                role,
            ),
        ).fetchone()["id"]
        submitted.append(payload["url"])
        return job

    monkeypatch.setattr(background, "submit", submit)
    jobs = background.enqueue_roles(conn, limit=3)
    assert len(jobs) == 2
    assert submitted[0].endswith("/2")  # specific first despite lower priority
    assert submitted[1].endswith("/1")  # then the best macro, and only one
    assert background.macro_used(conn, item.company_id, "cfo")
    assert background.enqueue_roles(conn, limit=3) == []  # second macro waits
    assert feed_flow  # imported module is the user-path counterpart


def test_user_feed_takes_specific_news_and_one_macro(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import feed_flow

    conn.execute("DROP TABLE ml_feed_contexts")
    conn.execute("ALTER TABLE recommendation_jobs ADD COLUMN role text")
    conn.execute("CREATE TABLE current_insights(company_id text,role text,status text)")
    feed_flow.ensure(conn)
    monkeypatch.setattr(feed_flow, "profiles", lambda: companies)
    monkeypatch.setattr(feed_flow, "failed_sources", lambda: set())
    monkeypatch.setattr(feed_flow, "remaining", lambda: 10)
    news = item.news.model_dump()
    ids = {}
    for n in ("rate", "wage", "niche"):
        payload = {
            **news,
            "id": news["source_id"] + "_0000000000" + str(len(ids)) + "a",
            "url": news["url"] + "/" + n,
        }
        ids[n] = conn.execute(
            "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s) RETURNING id",
            (payload["id"], Jsonb(payload)),
        ).fetchone()["id"]
    profile_hash = fingerprint(companies[item.company_id])
    for name, macro, rank in (
        ("rate", True, 45),
        ("wage", True, 44),
        ("niche", False, 20),
    ):
        conn.execute(
            "INSERT INTO ml_common_news(news_id,version,source_hash,status) VALUES(%s,%s,'x','ready')",
            (ids[name], background.VERSION),
        )
        conn.execute(
            """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons)
            VALUES(%s,%s,%s,%s,%s,%s)""",
            (
                ids[name],
                background.VERSION,
                item.company_id,
                profile_hash,
                rank,
                Jsonb(
                    {
                        "discovery_version": "event-discovery/4",
                        "macro": macro,
                        "primary": "x",
                        "events": [],
                    }
                ),
            ),
        )
    picked = []

    def submit(conn, payload, profile, role):
        picked.append(payload["url"].rsplit("/", 1)[1])
        return conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('queued',%s,%s,'fulltext-role-alfa/2',%s) RETURNING id",
            (ids[picked[-1]], profile["company_id"], role),
        ).fetchone()["id"]

    monkeypatch.setattr(feed_flow, "submit", submit)
    user = {"id": "u1", "company_id": item.company_id, "business_role": "cfo"}
    result = feed_flow.request_feed(conn, user)
    assert result["queued"] == 2
    assert picked == ["niche", "rate"]  # specific first, then a single macro
    assert background.macro_used(conn, item.company_id, "cfo")
