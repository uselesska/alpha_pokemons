"""One focused integration path on a dedicated local test container, never a VPS."""

import os

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from ml.event_impact_v1 import storage
from ml.event_impact_v1.__main__ import process_records
from ml.event_impact_v1.rules import RULES_FINGERPRINT, RULES_VERSION
from ml.event_impact_v1.test_discovery import example


def test_readonly_corpus_append_only_results_and_new_versions():
    dsn = os.environ.get("EVENT_IMPACT_TEST_DSN")
    if not dsn:
        pytest.skip("isolated stage-1 PostgreSQL not configured")
    params = conninfo_to_dict(dsn)
    assert params.get("host") == "127.0.0.1" and params.get("port") == "55475"
    writer = storage.connect(dsn, readonly=False)
    # This container is separate from every earlier smoke/test DB. No live calls run here.
    writer.execute("CREATE SCHEMA IF NOT EXISTS night_event_corpus")
    writer.execute(
        "CREATE TABLE IF NOT EXISTS public.news_input_versions(id bigint PRIMARY KEY,input_hash text NOT NULL,payload jsonb NOT NULL)"
    )
    writer.execute(
        "CREATE TABLE IF NOT EXISTS night_event_corpus.event_versions(event_id text,version integer,payload jsonb,PRIMARY KEY(event_id,version))"
    )
    writer.execute(
        "CREATE TABLE IF NOT EXISTS night_event_corpus.source_refs(event_id text,event_version integer,news_version_id bigint,input_hash text,evidence jsonb)"
    )
    writer.execute(
        "TRUNCATE night_event_corpus.source_refs,night_event_corpus.event_versions,public.news_input_versions"
    )
    storage.migrate(writer)
    writer.execute("TRUNCATE event_impact.discovery_results")
    record = example("Банк России повысил ключевую ставку.")
    ref = record["source_refs"][0]
    writer.execute(
        "INSERT INTO public.news_input_versions VALUES(%s,%s,%s)",
        (ref["news_version_id"], ref["input_hash"], Jsonb(ref["source"])),
    )
    writer.execute(
        "INSERT INTO night_event_corpus.event_versions VALUES(%s,%s,%s)",
        (record["event_id"], record["event_version"], Jsonb(record["payload"])),
    )
    writer.execute(
        "INSERT INTO night_event_corpus.source_refs VALUES(%s,%s,%s,%s,%s)",
        (
            record["event_id"],
            1,
            ref["news_version_id"],
            ref["input_hash"],
            Jsonb(ref["evidence"]),
        ),
    )
    before = writer.execute("SELECT * FROM public.news_input_versions").fetchall()
    reader = storage.connect(dsn, readonly=True)
    try:
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            reader.execute(
                "UPDATE public.news_input_versions SET input_hash=input_hash"
            )

        def run():
            return process_records(
                storage.corpus_events(reader),
                cached=lambda event: storage.existing(
                    writer, event, RULES_VERSION, RULES_FINGERPRINT
                ),
                persist=lambda result: storage.save(writer, result),
            )

        first = run()
        assert (
            first["counts"]["saved"] == 1 and first["counts"]["hypotheses_ready"] == 1
        )
        second = run()
        assert second["counts"]["cache_hits"] == 1 and second["counts"]["saved"] == 0
        assert (
            writer.execute(
                "SELECT count(*) AS n FROM event_impact.discovery_results"
            ).fetchone()["n"]
            == 1
        )
        writer.execute(
            "INSERT INTO night_event_corpus.event_versions VALUES(%s,2,%s)",
            (record["event_id"], Jsonb(record["payload"])),
        )
        writer.execute(
            "INSERT INTO night_event_corpus.source_refs VALUES(%s,2,%s,%s,%s)",
            (
                record["event_id"],
                ref["news_version_id"],
                ref["input_hash"],
                Jsonb(ref["evidence"]),
            ),
        )
        third = run()
        assert third["counts"]["saved"] == 1 and third["counts"]["cache_hits"] == 1
        assert (
            writer.execute(
                "SELECT count(*) AS n FROM event_impact.discovery_results"
            ).fetchone()["n"]
            == 2
        )
        assert (
            writer.execute("SELECT * FROM public.news_input_versions").fetchall()
            == before
        )
        # Cross-table source hash mismatch becomes an invalid record, not an empty result.
        writer.execute(
            "UPDATE night_event_corpus.source_refs SET input_hash=%s WHERE event_version=2",
            ("f" * 64,),
        )
        broken = run()
        assert broken["counts"]["invalid"] == 1 and broken["counts"]["cache_hits"] == 1
    finally:
        reader.close()
        writer.close()
