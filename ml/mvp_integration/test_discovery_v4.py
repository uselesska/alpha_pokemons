"""event-discovery/4 in the shared stages: scope, fan-out, Semantic and quotas."""

import json
from copy import deepcopy
from threading import Event

import pytest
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


def setup(conn, monkeypatch, *, affected, breadth="sector"):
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
            self.breadth = breadth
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
    # Product tables the macro quota reads (published cards and their jobs).
    conn.execute("ALTER TABLE recommendation_jobs ADD COLUMN IF NOT EXISTS role text")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS insight_candidates(job_id bigint UNIQUE,payload jsonb)"
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS insights(company_id text,role text,status text,
        news_version_id bigint,created_at timestamptz DEFAULT now(),visible boolean DEFAULT true)"""
    )
    # The product view hides cards of superseded news versions.
    conn.execute(
        "CREATE OR REPLACE VIEW current_insights AS SELECT * FROM insights WHERE visible"
    )
    job_tables(conn)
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
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role) VALUES(%s,'cfo')",
        (item.company_id,),
    )
    assert background.register_news(conn) == 1
    assert pairs(conn) == {}  # no text fan-out before events exist
    background.prepare_one(conn, Event())  # extraction
    background.prepare_one(conn, Event())  # scope + fan-out
    assert names(calls) == ["fulltext_event", "event_scope"]
    scope = conn.execute("SELECT status FROM ml_common_scopes").fetchone()
    assert scope["status"] == "ready"
    found = pairs(conn)
    # Paid work only for the active feed; the borrower's rate match is stored
    # but not queued, the stranger has no channel at all.
    assert set(found) == {item.company_id}
    stored = {
        r["company_id"] for r in conn.execute("SELECT company_id FROM ml_event_matches")
    }
    assert stored == {item.company_id, "U_900001"}
    reasons = found[item.company_id]["reasons"]
    assert reasons["discovery_version"] == "event-discovery/4"
    assert reasons["primary"] == "activity" and reasons["macro"] is False
    background.prepare_one(conn, Event())  # Semantic for the registered pair
    assert names(calls)[-1] == "semantic_decision"
    system = calls[-1]["messages"][0]["content"]
    context = json.loads(calls[-1]["messages"][1]["content"])
    assert "event-discovery/4" in system
    assert context["discovery"]["primary"] == "activity"
    ready = pairs(conn)[item.company_id]
    assert ready["status"] == "ready"
    # Activity was found, but the accepted bridge cites the loan: the pair
    # counts as macro for the quota.
    assert ready["reasons"]["used_macro"] is True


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
    from ml.mvp_integration import live_policy

    monkeypatch.setattr(live_policy, "background_open", lambda: True)
    conn.execute("DROP TABLE IF EXISTS ml_feed_job_origins")
    conn.execute(
        "CREATE TABLE ml_feed_job_origins(job_id bigint PRIMARY KEY,origin text NOT NULL)"
    )
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role) VALUES(%s,'cfo')",
        (item.company_id,),
    )
    news = item.news.model_dump()
    ids = {}
    for name, macro, rank in (
        ("rate", True, 40),
        ("wage", True, 45),
        ("niche", False, 30),
    ):
        payload = {
            **news,
            "id": news["source_id"] + "_0000000000" + str(len(ids)) + "b",
            "url": news["url"] + "/" + name,
        }
        ids[name] = conn.execute(
            "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s) RETURNING id",
            (payload["id"], Jsonb(payload)),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO ml_common_news(news_id,version,source_hash,status) VALUES(%s,%s,'x','ready')",
            (ids[name], background.VERSION),
        )
        conn.execute(
            """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons,status)
            VALUES(%s,%s,%s,%s,%s,%s,'ready')""",
            (
                ids[name],
                background.VERSION,
                item.company_id,
                fingerprint(companies[item.company_id]),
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

    def finish(name, *, published=False, used_macro=None):
        job = conn.execute(
            "UPDATE recommendation_jobs SET status='completed' WHERE news_input_version_id=%s RETURNING id",
            (ids[name],),
        ).fetchone()["id"]
        if published:
            discovery = (
                {} if used_macro is None else {"discovery": {"used_macro": used_macro}}
            )
            conn.execute(
                "INSERT INTO insight_candidates(job_id,payload) VALUES(%s,%s)",
                (job, Jsonb({"ml_payload": discovery})),
            )
            conn.execute(
                "INSERT INTO insights(company_id,role,status,news_version_id) VALUES(%s,'cfo','published',%s)",
                (item.company_id, ids[name]),
            )

    monkeypatch.setattr(background, "submit", submit)
    assert len(background.enqueue_roles(conn, limit=3)) == 2
    assert picked == ["niche", "wage"]  # specific first, then the best macro only
    assert background.macro_used(conn, item.company_id, "cfo")  # reserved while running
    finish("niche", published=True, used_macro=False)
    finish("wage")  # finished without a card: the slot is released
    assert not background.macro_used(conn, item.company_id, "cfo")
    assert len(background.enqueue_roles(conn, limit=3)) == 1 and picked[-1] == "rate"
    finish("rate", published=True, used_macro=True)
    assert background.macro_used(conn, item.company_id, "cfo")  # confirmed by the card


def test_specific_prediction_used_as_macro_takes_the_slot(common_db, monkeypatch):
    conn = common_db
    item, _, _ = setup(conn, monkeypatch, affected=[])
    news_id = conn.execute("SELECT id FROM news_input_versions").fetchone()["id"]
    job = conn.execute(
        "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('completed',%s,%s,'fulltext-role-alfa/2','cfo') RETURNING id",
        (news_id, item.company_id),
    ).fetchone()["id"]
    background.record_selection(
        conn, job, item.company_id, "cfo", news_id, False, "user"
    )
    conn.execute(
        "INSERT INTO insight_candidates(job_id,payload) VALUES(%s,%s)",
        (job, Jsonb({"ml_payload": {"discovery": {"used_macro": True}}})),
    )
    conn.execute(
        "INSERT INTO insights(company_id,role,status,news_version_id) VALUES(%s,'cfo','published',%s)",
        (item.company_id, news_id),
    )
    assert background.macro_used(conn, item.company_id, "cfo")


def test_blocked_macro_rows_do_not_starve_other_roles(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import live_policy

    monkeypatch.setattr(live_policy, "background_open", lambda: True)
    conn.execute("DROP TABLE IF EXISTS ml_feed_job_origins")
    conn.execute(
        "CREATE TABLE ml_feed_job_origins(job_id bigint PRIMARY KEY,origin text)"
    )
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role,last_requested) VALUES(%s,'cfo',now()),(%s,'ceo',now()-interval '1 hour')",
        (item.company_id, item.company_id),
    )
    news = item.news.model_dump()
    held = conn.execute(
        "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('completed',%s,%s,'x','cfo') RETURNING id",
        (
            conn.execute("SELECT id FROM news_input_versions").fetchone()["id"],
            item.company_id,
        ),
    ).fetchone()["id"]
    background.record_selection(conn, held, item.company_id, "cfo", 0, True, "user")
    conn.execute(
        "INSERT INTO insight_candidates(job_id,payload) VALUES(%s,'{}')", (held,)
    )
    conn.execute(
        "INSERT INTO insights(company_id,role,status,news_version_id) SELECT %s,'cfo','published',news_input_version_id FROM recommendation_jobs WHERE id=%s",
        (item.company_id, held),
    )
    for n in range(9):
        payload = {
            **news,
            "id": news["source_id"] + f"_00000000{n:04d}",
            "url": news["url"] + f"/{n}",
        }
        news_id = conn.execute(
            "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s) RETURNING id",
            (payload["id"], Jsonb(payload)),
        ).fetchone()["id"]
        conn.execute(
            "INSERT INTO ml_common_news(news_id,version,source_hash,status) VALUES(%s,%s,'x','ready')",
            (news_id, background.VERSION),
        )
        conn.execute(
            """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons,status)
            VALUES(%s,%s,%s,%s,50,%s,'ready')""",
            (
                news_id,
                background.VERSION,
                item.company_id,
                fingerprint(companies[item.company_id]),
                Jsonb(
                    {
                        "discovery_version": "event-discovery/4",
                        "macro": True,
                        "primary": "financing",
                        "events": [],
                    }
                ),
            ),
        )
    roles = []

    def submit(conn, payload, profile, role):
        roles.append(role)
        return conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('queued',0,%s,'x',%s) RETURNING id",
            (profile["company_id"], role),
        ).fetchone()["id"]

    monkeypatch.setattr(background, "submit", submit)
    # cfo has used its macro slot (published macro card); ceo has not.
    assert len(background.enqueue_roles(conn)) == 1 and roles == ["ceo"]


def test_opening_the_feed_keeps_the_context_active(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import feed_flow

    conn.execute("DROP TABLE ml_feed_contexts")
    feed_flow.ensure(conn)
    monkeypatch.setattr(feed_flow, "profiles", lambda: companies)
    conn.execute(
        """INSERT INTO ml_feed_contexts(company_id,role,user_id,last_requested)
        VALUES(%s,'cfo','u1',now()-interval '8 days')""",
        (item.company_id,),
    )
    assert item.company_id not in background.active_companies(conn)
    user = {"id": "u1", "company_id": item.company_id, "business_role": "cfo"}
    assert feed_flow.request_feed(conn, user)["state"] == "ready"
    assert item.company_id in background.active_companies(conn)


def test_user_feed_takes_specific_news_and_one_macro(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import feed_flow

    conn.execute("DROP TABLE ml_feed_contexts")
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


def construction_portfolio(item):
    """The repository's 115 profiles; the event names OKVED class 41."""
    from ml.event_scope_v1 import discovery

    return dict(discovery.portfolio())


def test_inactive_companies_are_offered_matches_and_queued_on_their_visit(
    common_db, monkeypatch
):
    conn = common_db
    item, _, _ = setup(
        conn,
        monkeypatch,
        affected=[
            {
                "okved": "41",
                "role": "regulated_subject",
                "channel": "regulation",
                "mechanism": "Если компания строит здания, меняются требования к проектам.",
                "fact_ids": [0],
            }
        ],
    )
    companies = construction_portfolio(item)
    monkeypatch.setattr(background, "profiles", lambda: companies)
    builders = [
        uid
        for uid, p in companies.items()
        if p["raw"]["MAINOKVED_CODE"].startswith("41")
    ]
    assert len(builders) > 12
    background.register_news(conn)
    background.prepare_one(conn, Event())
    background.prepare_one(conn, Event())
    stored = {
        r["company_id"]
        for r in conn.execute("SELECT company_id FROM ml_event_matches WHERE NOT macro")
    }
    assert set(builders) <= stored  # every builder kept, no cap
    assert pairs(conn) == {}  # no active feed: nothing paid in the background
    builder = builders[-1]

    from ml.mvp_integration import feed_flow

    conn.execute("DROP TABLE ml_feed_contexts")
    feed_flow.ensure(conn)
    monkeypatch.setattr(feed_flow, "profiles", lambda: companies)
    monkeypatch.setattr(feed_flow, "failed_sources", lambda: set())
    monkeypatch.setattr(feed_flow, "remaining", lambda: 10)
    picked = []

    def submit(conn, payload, profile, role):
        picked.append(profile["company_id"])
        return conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('queued',1,%s,'fulltext-role-alfa/2',%s) RETURNING id",
            (profile["company_id"], role),
        ).fetchone()["id"]

    monkeypatch.setattr(feed_flow, "submit", submit)
    user = {"id": "u2", "company_id": builder, "business_role": "cfo"}
    assert feed_flow.request_feed(conn, user)["queued"] == 1 and picked == [builder]
    assert set(pairs(conn)) == {builder}  # its own Semantic, queued on the visit


def test_one_outstanding_macro_pair_per_active_company(common_db, monkeypatch):
    conn = common_db
    item, _, _ = setup(conn, monkeypatch, affected=[])
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role) VALUES('U_900001','cfo')"
    )
    from ml.fulltext_recommendations import extract

    events = extract(item.news, FakeInference(), prepared=True)
    news = item.news.model_dump()
    ids = []
    for n in range(2):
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
    for news_id in ids:
        background.register_matches(conn, news_id, item.news, events, [])
    macro_pairs = conn.execute(
        "SELECT news_id FROM ml_common_pairs WHERE company_id='U_900001'"
    ).fetchall()
    assert [r["news_id"] for r in macro_pairs] == [ids[0]]


def test_incomplete_scope_is_not_read_as_no_channel(common_db, monkeypatch):
    conn = common_db
    _, _, calls = setup(conn, monkeypatch, affected=[])
    real = bounded_inference.BoundedInference

    class Timeout(real):
        def complete(self, body):
            if body["response_format"]["json_schema"]["name"] == "event_scope":
                calls.append(body)
                raise ValueError("gateway_timeout")
            return super().complete(body)

    monkeypatch.setattr(bounded_inference, "BoundedInference", Timeout)
    background.register_news(conn)
    background.prepare_one(conn, Event())
    background.prepare_one(conn, Event())
    scope = conn.execute("SELECT status,artifact FROM ml_common_scopes").fetchone()
    assert scope["status"] == "incomplete"
    assert scope["artifact"]["data"][0]["error"] == "gateway_timeout"
    background.prepare_one(conn, Event())
    assert (
        len(
            [
                c
                for c in calls
                if c["response_format"]["json_schema"]["name"] == "event_scope"
            ]
        )
        == 1
    )


def test_legacy_pair_does_not_hide_a_v4_match(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import feed_flow

    conn.execute("DROP TABLE ml_feed_contexts")
    feed_flow.ensure(conn)
    monkeypatch.setattr(feed_flow, "profiles", lambda: companies)
    monkeypatch.setattr(feed_flow, "failed_sources", lambda: set())
    monkeypatch.setattr(feed_flow, "remaining", lambda: 10)
    monkeypatch.setattr(background, "promote_for_company", lambda conn, uid: 0)
    news_id = conn.execute("SELECT id FROM news_input_versions").fetchone()["id"]
    profile_hash = fingerprint(companies[item.company_id])
    conn.execute(
        "INSERT INTO ml_common_news(news_id,version,source_hash,status) VALUES(%s,%s,'x','ready')",
        (news_id, background.VERSION),
    )
    conn.execute(
        """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons,status)
        VALUES(%s,%s,%s,%s,9,%s,'superseded')""",
        (
            news_id,
            background.VERSION,
            item.company_id,
            profile_hash,
            Jsonb(["financing_research"]),
        ),
    )
    conn.execute(
        """INSERT INTO ml_event_matches(news_id,version,company_id,profile_hash,event_id,
        event_fingerprint,macro,primary_channel,priority,match)
        VALUES(%s,%s,%s,%s,'e','f',false,'activity',80,'{}')""",
        (news_id, background.VERSION, item.company_id, profile_hash),
    )
    picked = []

    def submit(conn, payload, profile, role):
        picked.append(payload["id"])
        return conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('queued',%s,%s,'fulltext-role-alfa/2',%s) RETURNING id",
            (news_id, profile["company_id"], role),
        ).fetchone()["id"]

    monkeypatch.setattr(feed_flow, "submit", submit)
    user = {"id": "u1", "company_id": item.company_id, "business_role": "cfo"}
    assert feed_flow.request_feed(conn, user)["queued"] == 1


def job_tables(conn):
    """Columns of the product job table that reruns and publication touch."""
    for column in (
        "outcome text",
        "attempts integer DEFAULT 0",
        "started_at timestamptz",
        "finished_at timestamptz",
        "last_error text",
        "lease_token text",
        "lease_expires_at timestamptz",
        "available_at timestamptz DEFAULT now()",
        "company_profile_version_id bigint",
    ):
        conn.execute(
            f"ALTER TABLE recommendation_jobs ADD COLUMN IF NOT EXISTS {column}"
        )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS company_profile_versions(id bigserial PRIMARY KEY,company_id text,input_hash text)"
    )


def test_two_ready_macro_cards_publish_only_one(common_db, monkeypatch):
    conn = common_db
    item, _, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import runtime

    conn.execute("DROP TABLE insight_candidates")
    conn.execute(
        "CREATE TABLE insight_candidates(id bigserial PRIMARY KEY,job_id bigint UNIQUE,payload jsonb,verification_status text)"
    )
    news = item.news.model_dump()
    ids = []
    for n in range(3):
        payload = {
            **news,
            "id": news["source_id"] + f"_0000000001{n:02d}",
            "url": news["url"] + f"/{n}",
        }
        ids.append(
            conn.execute(
                "INSERT INTO news_input_versions(source_news_id,payload) VALUES(%s,%s) RETURNING id",
                (payload["id"], Jsonb(payload)),
            ).fetchone()["id"]
        )
    jobs = {}

    def candidate(news_id, used_macro):
        job = conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('completed',%s,%s,'fulltext-role-alfa/2','cfo') RETURNING id",
            (news_id, item.company_id),
        ).fetchone()["id"]
        cid = conn.execute(
            "INSERT INTO insight_candidates(job_id,payload,verification_status) VALUES(%s,%s,'review_required') RETURNING id",
            (job, Jsonb({"ml_payload": {"discovery": {"used_macro": used_macro}}})),
        ).fetchone()["id"]
        jobs[cid] = news_id
        return cid

    first, second, sector = (
        candidate(ids[0], True),
        candidate(ids[1], True),
        candidate(ids[2], False),
    )
    published = []

    def publish(conn, candidate_id):
        conn.execute(
            "UPDATE insight_candidates SET verification_status='approved' WHERE id=%s",
            (candidate_id,),
        )
        conn.execute(
            "INSERT INTO insights(company_id,role,status,news_version_id) VALUES(%s,'cfo','published',%s)",
            (item.company_id, jobs[candidate_id]),
        )
        published.append(candidate_id)
        return candidate_id

    # Both macro cards are ready in the same pass; nothing is published yet.
    for row in runtime.publishable_candidates(conn):
        runtime.publish_one(conn, row, publish)
    assert published == [first, sector]
    held = conn.execute(
        "SELECT verification_status FROM insight_candidates WHERE id=%s", (second,)
    ).fetchone()
    assert held["verification_status"] == "review_required"


def rerun_case(conn, monkeypatch, *, finished_before_pair=True):
    item, companies, _ = setup(conn, monkeypatch, affected=[])
    from ml.mvp_integration import feed_flow

    job_tables(conn)
    conn.execute("DROP TABLE ml_feed_contexts")
    feed_flow.ensure(conn)
    monkeypatch.setattr(feed_flow, "profiles", lambda: companies)
    monkeypatch.setattr(feed_flow, "failed_sources", lambda: set())
    monkeypatch.setattr(feed_flow, "remaining", lambda: 10)
    monkeypatch.setattr(background, "promote_for_company", lambda conn, uid: 0)
    profile_hash = fingerprint(companies[item.company_id])
    pv = conn.execute(
        "INSERT INTO company_profile_versions(company_id,input_hash) VALUES(%s,%s) RETURNING id",
        (item.company_id, profile_hash),
    ).fetchone()["id"]
    news_id = conn.execute("SELECT id FROM news_input_versions").fetchone()["id"]
    conn.execute(
        "INSERT INTO ml_common_news(news_id,version,source_hash,status) VALUES(%s,%s,'x','ready')",
        (news_id, background.VERSION),
    )
    job_time = (
        "now()-interval '1 hour'" if finished_before_pair else "now()+interval '1 hour'"
    )
    job = conn.execute(
        f"""INSERT INTO recommendation_jobs(status,outcome,news_input_version_id,company_id,
        pipeline_version,role,company_profile_version_id,finished_at,attempts)
        VALUES('completed','not_relevant',%s,%s,'fulltext-role-alfa/2','cfo',%s,{job_time},1)
        RETURNING id""",
        (news_id, item.company_id, pv),
    ).fetchone()["id"]
    conn.execute(
        """INSERT INTO ml_common_pairs(news_id,version,company_id,profile_hash,priority,reasons,status,artifact_hash)
        VALUES(%s,%s,%s,%s,90,%s,'ready','a1')""",
        (
            news_id,
            background.VERSION,
            item.company_id,
            profile_hash,
            Jsonb(
                {
                    "discovery_version": "event-discovery/4",
                    "macro": False,
                    "used_macro": False,
                    "primary": "activity",
                    "events": [],
                }
            ),
        ),
    )
    monkeypatch.setattr(
        feed_flow, "submit", lambda *a: pytest.fail("existing job must be reused")
    )
    user = {"id": "u1", "company_id": item.company_id, "business_role": "cfo"}
    return conn, job, user, feed_flow


def test_refusal_before_confirmation_is_rerun_once(common_db, monkeypatch):
    conn, job, user, feed_flow = rerun_case(common_db, monkeypatch)
    result = feed_flow.request_feed(conn, user, manual=True)
    assert result["state"] == "processing" and result["job_ids"] == [job]
    row = conn.execute(
        "SELECT status,outcome,attempts FROM recommendation_jobs WHERE id=%s", (job,)
    ).fetchone()
    assert (row["status"], row["outcome"], row["attempts"]) == ("queued", None, 0)
    # It ends with a refusal again: the same confirmation does not rerun it twice.
    conn.execute(
        "UPDATE recommendation_jobs SET status='completed',outcome='not_relevant',finished_at=now() WHERE id=%s",
        (job,),
    )
    conn.execute("UPDATE ml_feed_contexts SET last_requested=now()-interval '1 hour'")
    assert feed_flow.request_feed(conn, user, manual=True)["queued"] == 0


def test_refusal_after_confirmation_is_final(common_db, monkeypatch):
    conn, _, user, feed_flow = rerun_case(
        common_db, monkeypatch, finished_before_pair=False
    )
    assert feed_flow.request_feed(conn, user, manual=True)["queued"] == 0


def test_background_reruns_confirmed_refusals_for_active_feeds(common_db, monkeypatch):
    conn, job, user, _ = rerun_case(common_db, monkeypatch)
    from ml.mvp_integration import live_policy

    monkeypatch.setattr(live_policy, "background_open", lambda: True)
    conn.execute(
        "INSERT INTO ml_feed_contexts(company_id,role,user_id) VALUES(%s,'cfo','u1')",
        (user["company_id"],),
    )
    assert background.requeue_confirmed(conn) == [job]
    assert background.requeue_confirmed(conn) == []  # job is queued now


def test_lease_expired_job_is_rerun_on_confirmation(common_db, monkeypatch):
    conn, job, user, feed_flow = rerun_case(common_db, monkeypatch)
    conn.execute(
        "UPDATE recommendation_jobs SET status='failed',outcome=NULL,last_error='lease_expired' WHERE id=%s",
        (job,),
    )
    assert feed_flow.request_feed(conn, user, manual=True)["job_ids"] == [job]
    previous = conn.execute(
        "SELECT previous_outcome FROM ml_job_reruns WHERE job_id=%s", (job,)
    ).fetchone()
    assert previous["previous_outcome"] == "failed:lease_expired"


def test_hidden_old_version_does_not_hold_the_macro_slot(common_db, monkeypatch):
    conn = common_db
    item, _, _ = setup(conn, monkeypatch, affected=[])
    news_id = conn.execute("SELECT id FROM news_input_versions").fetchone()["id"]
    job = conn.execute(
        "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('completed',%s,%s,'fulltext-role-alfa/2','cfo') RETURNING id",
        (news_id, item.company_id),
    ).fetchone()["id"]
    background.record_selection(
        conn, job, item.company_id, "cfo", news_id, True, "user"
    )
    conn.execute(
        "INSERT INTO insight_candidates(job_id,payload) VALUES(%s,%s)",
        (job, Jsonb({"ml_payload": {"discovery": {"used_macro": True}}})),
    )
    conn.execute(
        "INSERT INTO insights(company_id,role,status,news_version_id,visible) VALUES(%s,'cfo','published',%s,false)",
        (item.company_id, news_id),
    )
    # The card of the superseded version is no longer in the feed.
    assert not background.macro_used(conn, item.company_id, "cfo")
    conn.execute("UPDATE insights SET visible=true")
    assert background.macro_used(conn, item.company_id, "cfo")


def test_profile_update_rematches_without_model_calls(common_db, monkeypatch):
    conn = common_db
    code = item_fixture.__wrapped__().company_profile["raw"]["MAINOKVED_CODE"]
    item, companies, calls = setup(
        conn,
        monkeypatch,
        affected=[
            {
                "okved": code[:5],
                "role": "seller",
                "channel": "demand",
                "mechanism": "Если компания продаёт этот товар, меняется спрос.",
                "fact_ids": [0],
            }
        ],
    )
    background.register_news(conn)
    background.prepare_one(conn, Event())
    background.prepare_one(conn, Event())
    before = len(calls)
    old_hash = fingerprint(companies[item.company_id])
    assert conn.execute(
        "SELECT 1 FROM ml_event_matches WHERE company_id=%s AND profile_hash=%s",
        (item.company_id, old_hash),
    ).fetchone()
    # A dot in the OKVED name, same code: the profile fingerprint changes.
    companies[item.company_id] = deepcopy(companies[item.company_id])
    companies[item.company_id]["raw"]["MAINOKVED_NAME"] += "."
    new_hash = fingerprint(companies[item.company_id])
    from ml.fulltext_recommendations import inference as cache_module

    monkeypatch.setattr(
        cache_module.Inference,
        "complete",
        lambda self, body: pytest.fail("no model call"),
    )
    assert background.rematch_stale(conn) == 1
    assert conn.execute(
        "SELECT 1 FROM ml_event_matches WHERE company_id=%s AND profile_hash=%s",
        (item.company_id, new_hash),
    ).fetchone()
    assert len(calls) == before
    assert background.rematch_stale(conn) == 0  # recorded against the new portfolio


def test_feed_does_not_read_stale_matches_as_no_channel(common_db, monkeypatch):
    conn = common_db
    item, companies, _ = setup(conn, monkeypatch, affected=[], breadth="sector")
    background.register_news(conn)
    background.prepare_one(conn, Event())
    background.prepare_one(conn, Event())
    from ml.mvp_integration import feed_flow

    conn.execute("DROP TABLE ml_feed_contexts")
    feed_flow.ensure(conn)
    uid = item.company_id
    companies[uid] = deepcopy(companies[uid])
    companies[uid]["raw"]["MAINOKVED_NAME"] += "."
    monkeypatch.setattr(feed_flow, "profiles", lambda: companies)
    monkeypatch.setattr(feed_flow, "failed_sources", lambda: set())
    monkeypatch.setattr(feed_flow, "remaining", lambda: 10)
    monkeypatch.setattr(background, "promote_for_company", lambda conn, uid: 0)
    picked = []

    def submit(conn, payload, profile, role):
        picked.append(profile["company_id"])
        return conn.execute(
            "INSERT INTO recommendation_jobs(status,news_input_version_id,company_id,pipeline_version,role) VALUES('queued',1,%s,'fulltext-role-alfa/2',%s) RETURNING id",
            (profile["company_id"], role),
        ).fetchone()["id"]

    monkeypatch.setattr(feed_flow, "submit", submit)
    user = {"id": "u3", "company_id": uid, "business_role": "cfo"}
    # Scope is ready but matched against the old profiles: not "no channel".
    assert feed_flow.request_feed(conn, user)["queued"] == 1 and picked == [uid]
