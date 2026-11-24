"""Direct read-only corpus queries; append-only stage-1 results in own schema."""

from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .contracts import CorpusEvent


def connect(dsn, *, readonly):
    connection = psycopg.connect(
        dsn,
        autocommit=True,
        row_factory=dict_row,
        connect_timeout=10,
        options=f"-c statement_timeout=20000 -c lock_timeout=5000 -c default_transaction_read_only={'on' if readonly else 'off'}",
    )
    if (
        connection.execute("SELECT current_database() AS db").fetchone()["db"]
        != "radar_ml_dev"
    ):
        connection.close()
        raise ValueError("refusing_non_dev_database")
    return connection


def migrate(connection):
    with connection.transaction():
        connection.execute(
            Path(__file__)
            .with_name("migrations")
            .joinpath("001_discovery.sql")
            .read_text()
        )


def corpus_events(connection):
    # Consistent source/event versions; no ID watermark, no imported corpus package.
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        with connection.cursor(name="impact_corpus_reader") as cursor:
            cursor.execute(
                "SELECT event_id,version,payload FROM night_event_corpus.event_versions ORDER BY event_id,version"
            )
            for row in cursor:
                sources = connection.execute(
                    """SELECT r.news_version_id,r.input_hash,r.evidence,
                n.payload AS source,n.input_hash AS stored_input_hash
                FROM night_event_corpus.source_refs r
                JOIN public.news_input_versions n ON n.id=r.news_version_id
                WHERE r.event_id=%s AND r.event_version=%s ORDER BY r.news_version_id""",
                    (row["event_id"], row["version"]),
                ).fetchall()
                if any(s["input_hash"] != s["stored_input_hash"] for s in sources):
                    yield {"event_id": row["event_id"], "error": "source_hash_changed"}
                    continue
                for source in sources:
                    del source["stored_input_hash"]
                yield {
                    "event_id": row["event_id"],
                    "event_version": row["version"],
                    "payload": row["payload"],
                    "source_refs": sources,
                }


def existing(connection, event: CorpusEvent, rules_version, rules_fingerprint):
    row = connection.execute(
        """SELECT result FROM event_impact.discovery_results
    WHERE event_id=%s AND event_version=%s AND rules_version=%s AND rules_fingerprint=%s AND input_fingerprint=%s""",
        (
            event.event_id,
            event.event_version,
            rules_version,
            rules_fingerprint,
            event.input_fingerprint(),
        ),
    ).fetchone()
    return row["result"] if row else None


def save(connection, result):
    row = connection.execute(
        """INSERT INTO event_impact.discovery_results
    (artifact_id,event_id,event_version,rules_version,rules_fingerprint,input_fingerprint,status,result)
    VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING artifact_id""",
        (
            result.artifact_id,
            result.event_id,
            result.event_version,
            result.rules_version,
            result.rules_fingerprint,
            result.input_fingerprint,
            result.status,
            Jsonb(result.model_dump()),
        ),
    ).fetchone()
    return row is not None
