from uuid import uuid4

import pytest

from ..conftest import disposable_dsn, ensure_corpus_schema
from .persistence import apply, migrate, rollback


def member(event_id, version=1):
    return {"event_id": event_id, "version": version}


def report(*members, report_id="r", group_id="g", omitted=()):
    decisions = [
        {"left": left, "right": right, "decision": "same_event", "method": "rules"}
        for index, left in enumerate(members)
        for right in members[index + 1 :]
        if (left, right) not in omitted
    ]
    return {
        "report_id": report_id,
        "policy_version": "test/1",
        "groups": [{"group_id": group_id, "members": members, "decisions": decisions}],
    }


def test_apply_rejects_transitive_only_group_without_database_access():
    a, b, c = map(member, ("a", "b", "c"))
    with pytest.raises(ValueError, match="missing_positive_pair_evidence"):
        apply(None, report(a, b, c, omitted=((a, c),)), ["g"])


def test_apply_requires_explicit_existing_group_ids():
    with pytest.raises(ValueError, match="unknown_approved_group"):
        apply(None, report(member("a"), member("b")), ["other"])


@pytest.fixture()
def database():
    dsn = disposable_dsn("NIGHT_EVENT_MATCH_TEST_DSN")
    import psycopg

    with (
        psycopg.connect(dsn, autocommit=False) as conn,
        conn.transaction(force_rollback=True),
    ):
        # Everything below, including the base corpus schema, is rolled back.
        ensure_corpus_schema(conn)
        migrate(conn)
        prefix = uuid4().hex
        for index in range(3):
            event_id = prefix + str(index)
            conn.execute(
                "INSERT INTO night_event_corpus.events(id) VALUES (%s)",
                (event_id,),
            )
            conn.execute(
                "INSERT INTO night_event_corpus.event_versions(event_id,version,payload) VALUES (%s,1,'{}')",
                (event_id,),
            )
        yield conn, prefix, [member(prefix + str(i)) for i in range(3)]


def test_replay_extension_and_reverse_rollback(database):
    conn, prefix, (a, b, c) = database
    first_report = report(a, b, report_id=prefix + "1")
    first = apply(conn, first_report, ["g"])["applications"][0]
    assert first["canonical_event_id"] == a["event_id"]
    assert apply(conn, first_report, ["g"])["applications"][0] == first
    extended = apply(conn, report(a, b, c, report_id=prefix + "2"), ["g"])[
        "applications"
    ][0]
    assert extended["canonical_event_id"] == first["canonical_event_id"]
    with pytest.raises(ValueError, match="application_has_dependents"):
        rollback(conn, first["application_id"])
    assert rollback(conn, extended["application_id"])["status"] == "rolled_back"
    assert rollback(conn, first["application_id"])["status"] == "rolled_back"
    assert (
        apply(conn, first_report, ["g"])["applications"][0]["status"] == "rolled_back"
    )
    assert conn.execute(
        "SELECT count(*) FROM night_event_corpus.event_versions WHERE event_id IN (%s,%s,%s)",
        (a["event_id"], b["event_id"], c["event_id"]),
    ).fetchone() == (3,)


def test_stale_version_and_atomic_multi_group_error(database):
    conn, prefix, (a, b, c) = database
    invalid = report(a, b, report_id=prefix, group_id="valid")
    invalid["groups"].extend(
        report(c, member(prefix + "missing"), group_id="bad")["groups"]
    )
    with pytest.raises(ValueError, match="stale_event_version"):
        apply(conn, invalid, ["valid", "bad"])
    assert conn.execute(
        "SELECT count(*) FROM night_event_corpus.event_match_applications WHERE report_id=%s",
        (prefix,),
    ).fetchone() == (0,)


def test_publication_and_publisher_counts_preserve_source_links(database):
    from psycopg.types.json import Jsonb

    conn, prefix, (a, b, _) = database
    input_ids = []
    for index, (publication, publisher) in enumerate(
        (
            (0, "One Press"),
            (0, "One Press"),
            (1, " one  press "),
            (2, "Other Press"),
            (3, None),
        )
    ):
        source_id = "s" + prefix + str(index)
        if publisher is not None:
            conn.execute(
                """INSERT INTO public.ingest_sources (id,name,publisher,kind,url)
                   VALUES (%s,%s,%s,'media','https://example.org')""",
                (source_id, source_id, publisher),
            )
        article_id = "test" + prefix + "_" + f"{publication:012x}"
        payload = {
            "id": article_id,
            "schema_version": "news-fulltext/1",
            "title": "Title",
            "body": "Evidence",
            "source_id": source_id,
        }
        input_hash = f"{index:064x}"
        version = conn.execute(
            """INSERT INTO public.news_input_versions
               (source_news_id, schema_version, input_hash, payload)
               VALUES (%s,'news-fulltext/1',%s,%s) RETURNING id""",
            (article_id, input_hash, Jsonb(payload)),
        ).fetchone()[0]
        job_id = conn.execute(
            """INSERT INTO night_event_corpus.jobs (news_version_id,pipeline,input_hash)
               VALUES (%s,%s,%s) RETURNING id""",
            (version, prefix, input_hash),
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO night_event_corpus.source_refs
               (event_id,event_version,news_version_id,job_id,input_hash,evidence)
               VALUES (%s,1,%s,%s,%s,'["evidence"]')""",
            ((a if index == 0 else b)["event_id"], version, job_id, input_hash),
        )
        input_ids.append(version)
    applied = apply(conn, report(a, b, report_id=prefix), ["g"])["applications"][0]
    canonical_id = applied["canonical_event_id"]
    assert conn.execute(
        """SELECT event_count,publication_count,publisher_count,unknown_publisher_publications
           FROM night_event_corpus.event_match_groups WHERE canonical_event_id=%s""",
        (canonical_id,),
    ).fetchone() == (2, 4, 2, 1)
    assert conn.execute(
        """SELECT count(*) FROM night_event_corpus.event_match_sources
           WHERE canonical_event_id=%s AND evidence='["evidence"]'""",
        (canonical_id,),
    ).fetchone() == (5,)
    rollback(conn, applied["application_id"])
    assert conn.execute(
        "SELECT count(*) FROM night_event_corpus.source_refs WHERE news_version_id=ANY(%s)",
        (input_ids,),
    ).fetchone() == (5,)
