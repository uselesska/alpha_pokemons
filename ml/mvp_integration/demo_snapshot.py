"""Demo snapshot: published cards with their traces from a real run (data/demo-snapshot).

The jury must see a working feed even when the LLM key is missing, rejected or out
of budget. `export` saves published feed cards of the chosen companies together
with their agent_traces/agent_trace_steps; ml-seed `load`s them into an empty or
partial database without touching existing rows. New news is still processed live
("Проверить новые новости"); the snapshot is only the starting feed.

    docker compose exec -T py-ai python -m ml.mvp_integration.demo_snapshot \
        export U_102920 U_49836 > data/demo-snapshot/insights.json
"""

import argparse
import json
import os
import sys

import psycopg
from psycopg.types.json import Jsonb

from ml.mvp_integration.smoke import ROOT

SNAPSHOT = ROOT / "data/demo-snapshot/insights.json"
SCHEMA = "demo-snapshot/1"
# References to rows that the snapshot does not carry (legacy ingest, admin analyses).
DETACHED = {
    "insights": ("cluster_id", "news_id", "news_version_id"),
    "agent_traces": ("news_id", "analysis_id", "user_id", "request_id"),
}


def export(conn, companies):
    items = []
    insights = conn.execute(
        """SELECT to_jsonb(i) FROM current_insights i JOIN agent_traces t ON t.id=i.trace_id
        WHERE i.status='published' AND t.purpose='feed' AND i.company_id=ANY(%s)
        ORDER BY i.company_id,i.role,i.impact_score DESC,i.id""",
        (list(companies),),
    ).fetchall()
    for (insight,) in insights:
        (trace,) = conn.execute(
            "SELECT to_jsonb(t) FROM agent_traces t WHERE id=%s",
            (insight["trace_id"],),
        ).fetchone()
        steps = [
            step
            for (step,) in conn.execute(
                "SELECT to_jsonb(s) FROM agent_trace_steps s WHERE trace_id=%s ORDER BY seq",
                (insight["trace_id"],),
            )
        ]
        for table, row in (("insights", insight), ("agent_traces", trace)):
            for column in DETACHED[table]:
                row[column] = None
        items.append({"insight": insight, "trace": trace, "steps": steps})
    return {"schema_version": SCHEMA, "items": items}


def load(conn, snapshot):
    """Insert missing cards and traces; returns the number of new cards."""
    if snapshot.get("schema_version") != SCHEMA:
        raise ValueError("unsupported_demo_snapshot")
    added = 0
    for item in snapshot["items"]:
        insight = item["insight"]
        if conn.execute(
            "SELECT 1 FROM insights WHERE id=%s", (insight["id"],)
        ).fetchone():
            continue
        conn.execute(
            """INSERT INTO agent_traces SELECT * FROM jsonb_populate_record(NULL::agent_traces, %s)
            ON CONFLICT (id) DO NOTHING""",
            (Jsonb(item["trace"]),),
        )
        for step in item["steps"]:
            conn.execute(
                """INSERT INTO agent_trace_steps SELECT * FROM jsonb_populate_record(NULL::agent_trace_steps, %s)
                ON CONFLICT DO NOTHING""",
                (Jsonb(step),),
            )
        # A newer live card for the same news supersedes the snapshot one.
        newer = conn.execute(
            """SELECT 1 FROM insights WHERE company_id=%s AND role=%s AND status='published'
            AND card#>>'{sources,0,url}'=%s""",
            (
                insight["company_id"],
                insight["role"],
                insight["card"]["sources"][0]["url"],
            ),
        ).fetchone()
        row = dict(insight, status="hidden" if newer else insight["status"])
        conn.execute(
            """INSERT INTO insights SELECT * FROM jsonb_populate_record(NULL::insights, %s)
            ON CONFLICT (id) DO NOTHING""",
            (Jsonb(row),),
        )
        added += not newer
    return added


def load_file(conn, path=SNAPSHOT):
    if os.environ.get("DEMO_SNAPSHOT", "1") == "0" or not path.exists():
        return 0
    return load(conn, json.loads(path.read_text(encoding="utf-8")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("export",))
    parser.add_argument("companies", nargs="+")
    args = parser.parse_args()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        snapshot = export(conn, args.companies)
    # JSON to stdout: the container has no write access to data/, the host redirects it.
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    sys.stdout.write(json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n")
    print(f"demo snapshot: {len(snapshot['items'])} cards", file=sys.stderr)


if __name__ == "__main__":
    main()
