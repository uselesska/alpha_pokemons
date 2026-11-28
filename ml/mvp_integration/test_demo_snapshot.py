"""Demo snapshot round trip on an empty schema: cards, traces and steps, no duplicates."""

import json

from psycopg.types.json import Jsonb

from ml.mvp_integration import demo_snapshot
from ml.mvp_integration.smoke import ROOT
from ml.mvp_integration.test_seed import conn  # noqa: F401 — isolated schema fixture

CARD = json.loads(
    (ROOT / "contracts/fixtures/insights/U_9000001__key_rate.json").read_text(
        encoding="utf-8"
    )
)


def publish(conn, card):  # noqa: F811
    conn.execute(
        """INSERT INTO agent_traces(id,purpose,company_id,role,insight_id,status,outcome,plan,steps_count,finished_at)
        VALUES(%s,'feed',%s,%s,%s,'completed','relevant','["Событие"]',1,now())""",
        (card["trace_id"], card["company_id"], card["role"], card["id"]),
    )
    conn.execute(
        """INSERT INTO agent_trace_steps(trace_id,seq,stage,name,status,summary,source_ids)
        VALUES(%s,1,'tool','extract','ok','Факты события',%s)""",
        (card["trace_id"], [card["sources"][0]["id"]]),
    )
    conn.execute(
        "INSERT INTO insights(id,company_id,role,card) VALUES(%s,%s,%s,%s)",
        (card["id"], card["company_id"], card["role"], Jsonb(card)),
    )


def test_export_and_load_round_trip(conn):  # noqa: F811
    publish(conn, CARD)
    snapshot = demo_snapshot.export(conn, [CARD["company_id"]])
    assert len(snapshot["items"]) == 1
    assert snapshot["items"][0]["steps"][0]["summary"] == "Факты события"

    for table in ("insights", "agent_trace_steps", "agent_traces"):
        conn.execute(f"DELETE FROM {table}")
    snapshot = json.loads(json.dumps(snapshot))  # as read from the committed file
    assert demo_snapshot.load(conn, snapshot) == 1
    assert demo_snapshot.load(conn, snapshot) == 0
    card, status = conn.execute("SELECT card,status FROM insights").fetchone()
    assert card == CARD and status == "published"
    assert conn.execute("SELECT count(*) FROM agent_trace_steps").fetchone()[0] == 1


def test_live_card_for_same_news_hides_snapshot_card(conn):  # noqa: F811
    publish(conn, CARD)
    snapshot = json.loads(json.dumps(demo_snapshot.export(conn, [CARD["company_id"]])))
    conn.execute("DELETE FROM insights")
    live = dict(CARD, id=CARD["id"] + "_live")
    conn.execute(
        "INSERT INTO insights(id,company_id,role,card) VALUES(%s,%s,%s,%s)",
        (live["id"], live["company_id"], live["role"], Jsonb(live)),
    )
    assert demo_snapshot.load(conn, snapshot) == 0
    assert (
        conn.execute(
            "SELECT status FROM insights WHERE id=%s", (CARD["id"],)
        ).fetchone()[0]
        == "hidden"
    )


def test_archived_impact_keeps_reviewed_json_and_feed_rank(conn):  # noqa: F811
    from ml.mvp_integration.seed import backfill_impact

    old = json.loads(demo_snapshot.SNAPSHOT.read_text())["items"][0]["insight"]["card"]
    publish(conn, old)
    with conn.transaction():
        assert backfill_impact(conn) == 1
        assert backfill_impact(conn) == 0
    raw, rank = conn.execute("SELECT card,impact_score FROM insights").fetchone()
    card, shown_rank = conn.execute(
        "SELECT card,impact_score FROM current_insights"
    ).fetchone()
    assert raw == old and shown_rank == rank
    assert card["impact"]["level"] == "medium"
    assert card["relevance"]["assessment"]["impact_status"] == "qualitative_exposure_v1"
    conn.execute(
        "UPDATE insights SET card = card || %s", (Jsonb({"headline": "Updated"}),)
    )
    assert conn.execute("SELECT legacy_impact FROM insights").fetchone() == (None,)
