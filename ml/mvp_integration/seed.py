"""Idempotent runtime seed for the 115 observed profiles (docker compose: ml-seed).

- companies: rows from the frozen profiles that are missing (organizer CSV loaded
  by cmd/seed wins; with the synthetic set only, /company/profile still works);
- company_profile_versions: the frozen profile of every company;
- users: mvp_<id>_<role> for 5 roles + mvp_admin, password DEMO_AUTH_PASSWORD;
- research_documents/research_chunks: committed bank excerpts for chat search;
- insights + traces from data/demo-snapshot (DEMO_SNAPSHOT=0 skips), see demo_snapshot.py.

`--web-list PATH` writes the company/role/login list used by the login screen.
"""

import argparse
import base64
import hashlib
import json
import os
import re
import secrets

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from ml.mvp_integration import demo_snapshot
from ml.mvp_integration.cohort import ROLES, accounts, login_for
from ml.mvp_integration.impact import stored_estimate
from ml.mvp_integration.smoke import ROOT
from ml.semantic_feed_v1.semantic import fingerprint

PROFILES = ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl"
OKVED = re.compile(r"^(\d{1,2})(?:\.(\d{1,2}))?(?:\.(\d{1,2}))?$")


def load_profiles():
    return [
        json.loads(line) for line in PROFILES.read_text(encoding="utf-8").splitlines()
    ]


def password_hash(password):
    """Same format as services/go-api/internal/auth/password.go."""
    salt = secrets.token_bytes(16)
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000, 32)
    encode = lambda raw: base64.b64encode(raw).decode().rstrip("=")
    return f"pbkdf2-sha256$600000${encode(salt)}${encode(key)}"


def okved_levels(code):
    match = OKVED.match((code or "").strip())
    if not match:
        return None, None, None
    cls = match[1].zfill(2)
    sub = cls + "." + match[2][:1] if match[2] else None
    group = cls + "." + match[2] if match[2] and len(match[2]) == 2 else None
    return cls, sub, group


def seed_companies(conn, profiles):
    columns = {
        row[0]: row[1]
        for row in conn.execute(
            """SELECT column_name,data_type FROM information_schema.columns
            WHERE table_schema=current_schema() AND table_name='companies'"""
        )
    }
    added = 0
    for profile in profiles:
        values = {"synthetic_u": profile["company_id"]}
        for key, raw in profile["raw"].items():
            field = key.lower()
            if field not in columns or field == "synthetic_u":
                continue
            if columns[field] == "boolean":
                values[field] = {"1": True, "1.0": True, "0": False, "0.0": False}.get(
                    raw
                )
            else:
                values[field] = raw or None
        cls, sub, group = okved_levels(profile["raw"].get("MAINOKVED_CODE"))
        values.update(okved_class=cls, okved_subclass=sub, okved_group=group)
        values["fts_countries"] = profile["derived"]["fts"]["reported_countries"]
        cursor = conn.execute(
            sql.SQL(
                "INSERT INTO companies({}) VALUES({}) ON CONFLICT(synthetic_u) DO NOTHING"
            ).format(
                sql.SQL(",").join(map(sql.Identifier, values)),
                sql.SQL(",").join(sql.Placeholder() for _ in values),
            ),
            list(values.values()),
        )
        added += cursor.rowcount
    return added


def seed_profile_versions(conn, profiles):
    for profile in profiles:
        conn.execute(
            """INSERT INTO company_profile_versions(company_id,schema_version,input_hash,payload)
            VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (
                profile["company_id"],
                profile["schema_version"],
                fingerprint(profile),
                Jsonb(profile),
            ),
        )


def seed_users(conn, password):
    """New accounts get the password; existing ones keep theirs (as cmd/seed -demo-users).

    All test accounts share one password, so one PBKDF2 hash serves the whole run.
    """
    existing = {row[0] for row in conn.execute("SELECT login FROM users")}
    missing = [a for a in accounts() if a[0] not in existing]
    if not missing:
        return
    hashed = password_hash(password)
    for login, company, role in missing:
        conn.execute(
            """INSERT INTO users(id,login,password_hash,access_role,company_id,business_role)
            VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(login) DO NOTHING""",
            (
                "usr_" + login,
                login,
                hashed,
                "admin" if company is None else "company_user",
                company,
                role,
            ),
        )


def seed_research(conn):
    catalog = json.loads(
        (ROOT / "data/alfa-research/catalog.json").read_text(encoding="utf-8")
    )
    excerpts = json.loads(
        (ROOT / "data/alfa-research/excerpts.json").read_text(encoding="utf-8")
    )
    for item in catalog["items"]:
        conn.execute(
            """INSERT INTO research_documents(id,file,title,series,published,pages,stale,topics,url)
            VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO UPDATE SET
            file=excluded.file,title=excluded.title,series=excluded.series,published=excluded.published,
            pages=excluded.pages,stale=excluded.stale,topics=excluded.topics,url=excluded.url""",
            (
                item["id"],
                item["file"],
                item["title"],
                item.get("series"),
                item["date"],
                item["pages"],
                item["stale"],
                item["topics"],
                item.get("url"),
            ),
        )
    conn.execute("DELETE FROM research_chunks WHERE extractor='excerpts.json'")
    numbers = {}
    for excerpt in excerpts["excerpts"]:
        key = (excerpt["document_id"], excerpt["page"])
        numbers[key] = numbers.get(key, -1) + 1
        conn.execute(
            """INSERT INTO research_chunks(document_id,page,chunk_no,section,content,extractor)
            VALUES(%s,%s,%s,%s,%s,'excerpts.json') ON CONFLICT DO NOTHING""",
            (*key, 1000 + numbers[key], excerpt["claim_key"], excerpt["quote"]),
        )


def web_list(profiles):
    return [
        {
            "id": p["company_id"],
            "industry": p["raw"]["MAINOKVED_NAME"],
            "region": p["raw"]["REGION"],
            "roles": [
                {"role": r, "login": login_for(p["company_id"], r)} for r in ROLES
            ],
        }
        for p in profiles
    ]


def backfill_impact(conn):
    # Lock and recheck each old card before attaching a derived estimate.
    # Only fetch small batches of the full JSON, including on imported databases.
    last_id = ""
    updated = 0
    while True:
        rows = conn.execute(
            """SELECT id,card FROM insights WHERE id > %s AND legacy_impact IS NULL
               AND card #>> '{impact,level}' = 'unknown'
               AND card #>> '{relevance,assessment,impact_status}' = 'not_assessed'
               ORDER BY id LIMIT 100 FOR UPDATE""",
            (last_id,),
        ).fetchall()
        if not rows:
            return updated
        for ident, card in rows:
            estimate = stored_estimate(card)
            if estimate:
                conn.execute(
                    "UPDATE insights SET legacy_impact=%s WHERE id=%s",
                    (Jsonb(estimate), ident),
                )
                updated += 1
        last_id = rows[-1][0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-list", help="write the login-screen list and exit")
    args = parser.parse_args()
    profiles = load_profiles()
    if args.web_list:
        with open(args.web_list, "w", encoding="utf-8", newline="\n") as out:
            out.write(
                json.dumps(web_list(profiles), ensure_ascii=False, indent=2) + "\n"
            )
        return
    password = os.environ.get("DEMO_AUTH_PASSWORD", "")
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        added = seed_companies(conn, profiles)
        seed_profile_versions(conn, profiles)
        seed_research(conn)
        cards = demo_snapshot.load_file(conn)
        estimated = backfill_impact(conn)
        if 12 <= len(password.encode()) <= 1024:
            seed_users(conn, password)
            users = "учётки mvp_* готовы"
        else:
            users = "DEMO_AUTH_PASSWORD не задан (12–1024 байт): учётки не созданы"
    print(
        f"ml-seed: профилей {len(profiles)}, новых компаний {added}, демо-карточек {cards}; оценено старых карточек {estimated}; {users}",
        flush=True,
    )


if __name__ == "__main__":
    main()
