"""Transactional application and rollback of approved Event Corpus groups."""

from itertools import combinations
from pathlib import Path

from ..contracts import digest
from ..database import target_database

# Serialize group application and rollback while leaving extraction jobs independent.
LOCK_SQL = "SELECT pg_advisory_xact_lock(747102, 3)"


def _check_database(cursor):
    cursor.execute("SELECT current_database() AS name")
    if cursor.fetchone()["name"] != target_database():
        raise ValueError("refusing_unexpected_database")


def migrate(conn):
    """Provision matching persistence using the ML schema owner."""
    from psycopg.rows import dict_row

    with conn.transaction(), conn.cursor(row_factory=dict_row) as cursor:
        _check_database(cursor)
        cursor.execute(
            Path(__file__).with_name("schema.sql").read_text(encoding="utf-8-sig")
        )


def _member(value):
    event_id = value.get("event_id")
    version = value.get("version")
    if (
        not isinstance(event_id, str)
        or not event_id
        or type(version) is not int
        or version < 1
    ):
        raise ValueError("invalid_group_member")
    return event_id, version


def _proposals(report, approved_group_ids):
    report_id = report.get("report_id")
    policy_version = report.get("policy_version")
    if (
        not isinstance(report_id, str)
        or not report_id
        or not isinstance(policy_version, str)
        or not policy_version
    ):
        raise ValueError("missing_report_identity")
    if not approved_group_ids or len(set(approved_group_ids)) != len(
        approved_group_ids
    ):
        raise ValueError("invalid_approved_groups")
    groups = {g["group_id"]: g for g in report["groups"]}
    if len(groups) != len(report["groups"]):
        raise ValueError("duplicate_group_id")
    claimed_ids = set()
    for group_id in approved_group_ids:
        if group_id not in groups:
            raise ValueError("unknown_approved_group")
        group = groups[group_id]
        if group.get("eligible_for_apply") is False:
            raise ValueError("group_is_report_only")
        members = sorted(_member(item) for item in group["members"])
        member_ids = {event_id for event_id, _ in members}
        if (
            len(member_ids) < 2
            or len(member_ids) != len(members)
            or member_ids & claimed_ids
        ):
            raise ValueError("invalid_or_overlapping_group_members")
        claimed_ids.update(member_ids)
        expected = set(combinations(members, 2))
        positive = set()
        for decision in group["decisions"]:
            pair = tuple(
                sorted((_member(decision["left"]), _member(decision["right"])))
            )
            if pair not in expected or pair in positive:
                raise ValueError("invalid_group_decision")
            if decision["decision"] != "same_event" or decision.get("method") not in {
                "rules",
                "model",
            }:
                raise ValueError("contradictory_group_decision")
            if decision["method"] == "model" and not all(
                (decision.get("evidence") or {}).get(side) for side in ("left", "right")
            ):
                raise ValueError("missing_model_evidence")
            positive.add(pair)
        if expected != positive:
            raise ValueError("missing_positive_pair_evidence")
        yield group, members


def _current_events(cursor, members):
    event_ids = [event_id for event_id, _ in members]
    cursor.execute(
        """SELECT id, created_at FROM night_event_corpus.events
           WHERE id=ANY(%s) ORDER BY id FOR UPDATE""",
        (event_ids,),
    )
    events = cursor.fetchall()
    if len(events) != len(members):
        raise ValueError("stale_event_version")
    cursor.execute(
        """SELECT event_id, max(version) AS version FROM night_event_corpus.event_versions
           WHERE event_id=ANY(%s) GROUP BY event_id""",
        (event_ids,),
    )
    actual = {(row["event_id"], row["version"]) for row in cursor.fetchall()}
    if actual != set(members):
        raise ValueError("stale_event_version")
    return events


def _resolve_group(cursor, members, events):
    event_ids = [event_id for event_id, _ in members]
    cursor.execute(
        """SELECT DISTINCT canonical_event_id FROM night_event_corpus.event_match_members
           WHERE event_id=ANY(%s) AND removed_at IS NULL""",
        (event_ids,),
    )
    active_groups = [row["canonical_event_id"] for row in cursor.fetchall()]
    if len(active_groups) > 1:
        raise ValueError("multiple_active_groups_require_review")
    if not active_groups:
        first = min(events, key=lambda event: (event["created_at"], event["id"]))
        return first["id"], members

    canonical_id = active_groups[0]
    cursor.execute(
        """SELECT event_id, event_version FROM night_event_corpus.event_match_members
           WHERE canonical_event_id=%s AND removed_at IS NULL""",
        (canonical_id,),
    )
    requested = dict(members)
    added = set(members)
    for row in cursor.fetchall():
        event_id, version = row["event_id"], row["event_version"]
        if event_id not in requested:
            raise ValueError("missing_active_group_member")
        if requested[event_id] < version:
            raise ValueError("stale_event_version")
        added.discard((event_id, version))
    return canonical_id, sorted(added)


def _apply_group(cursor, report, group, members):
    from psycopg.types.json import Jsonb

    report_id, group_id, policy_version = (
        report["report_id"],
        group["group_id"],
        report["policy_version"],
    )
    application_id = digest([report_id, group_id])
    proposal = {"group": group, "snapshot": report.get("snapshot")}
    cursor.execute(
        """SELECT canonical_event_id, policy_version, proposal, rolled_back_at
           FROM night_event_corpus.event_match_applications WHERE application_id=%s""",
        (application_id,),
    )
    existing = cursor.fetchone()
    if existing is not None:
        if existing["policy_version"] != policy_version or digest(
            existing["proposal"]
        ) != digest(proposal):
            raise ValueError("reused_report_identity")
        status = "rolled_back" if existing["rolled_back_at"] else "applied"
        return {
            "application_id": application_id,
            "group_id": group_id,
            "canonical_event_id": existing["canonical_event_id"],
            "status": status,
        }

    events = _current_events(cursor, members)
    canonical_id, added = _resolve_group(cursor, members, events)
    if not added:
        return {
            "application_id": None,
            "group_id": group_id,
            "canonical_event_id": canonical_id,
            "status": "already_grouped",
        }

    cursor.execute(
        """INSERT INTO night_event_corpus.event_match_applications
           (application_id, report_id, group_id, canonical_event_id, policy_version, proposal)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (
            application_id,
            report_id,
            group_id,
            canonical_id,
            policy_version,
            Jsonb(proposal),
        ),
    )
    for event_id, version in added:
        cursor.execute(
            """UPDATE night_event_corpus.event_match_members SET removed_at=now()
               WHERE event_id=%s AND removed_at IS NULL""",
            (event_id,),
        )
        cursor.execute(
            """INSERT INTO night_event_corpus.event_match_members
               (application_id, canonical_event_id, event_id, event_version)
               VALUES (%s, %s, %s, %s)""",
            (application_id, canonical_id, event_id, version),
        )
    return {
        "application_id": application_id,
        "group_id": group_id,
        "canonical_event_id": canonical_id,
        "status": "applied",
    }


def apply(conn, report, approved_group_ids):
    """Apply explicitly selected groups in one transaction."""
    proposals = list(_proposals(report, approved_group_ids))
    from psycopg.rows import dict_row

    with conn.transaction(), conn.cursor(row_factory=dict_row) as cursor:
        _check_database(cursor)
        cursor.execute(LOCK_SQL)
        applications = [
            _apply_group(cursor, report, group, members) for group, members in proposals
        ]
    return {"applications": applications}


def rollback(conn, application_id):
    """Undo an application after any later applications for that group are undone."""
    from psycopg.rows import dict_row

    with conn.transaction(), conn.cursor(row_factory=dict_row) as cursor:
        _check_database(cursor)
        cursor.execute(LOCK_SQL)
        cursor.execute(
            """SELECT seq, canonical_event_id, rolled_back_at
               FROM night_event_corpus.event_match_applications WHERE application_id=%s""",
            (application_id,),
        )
        row = cursor.fetchone()
        if row is None:
            raise ValueError("unknown_application")
        if not row["rolled_back_at"]:
            cursor.execute(
                """SELECT 1 FROM night_event_corpus.event_match_applications
                   WHERE canonical_event_id=%s AND seq>%s AND rolled_back_at IS NULL LIMIT 1""",
                (row["canonical_event_id"], row["seq"]),
            )
            if cursor.fetchone():
                raise ValueError("application_has_dependents")
            cursor.execute(
                """UPDATE night_event_corpus.event_match_members SET removed_at=now()
                   WHERE application_id=%s AND removed_at IS NULL
                   RETURNING event_id""",
                (application_id,),
            )
            removed = [item["event_id"] for item in cursor.fetchall()]
            for event_id in removed:
                cursor.execute(
                    """UPDATE night_event_corpus.event_match_members SET removed_at=NULL
                       WHERE event_id=%s AND application_id=(
                         SELECT m.application_id
                         FROM night_event_corpus.event_match_members m
                         JOIN night_event_corpus.event_match_applications a USING (application_id)
                         WHERE m.event_id=%s AND a.canonical_event_id=%s AND a.seq<%s
                           AND a.rolled_back_at IS NULL
                         ORDER BY a.seq DESC LIMIT 1)""",
                    (event_id, event_id, row["canonical_event_id"], row["seq"]),
                )
            cursor.execute(
                """UPDATE night_event_corpus.event_match_applications SET rolled_back_at=now()
                   WHERE application_id=%s""",
                (application_id,),
            )
    return {"application_id": application_id, "status": "rolled_back"}
