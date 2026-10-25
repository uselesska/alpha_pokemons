"""Local demonstration accounts and observed company fields only; no fake ML cards."""

import base64
import hashlib
import json
import os
import secrets

import psycopg
from psycopg import sql

from ml.mvp_integration.cohort import (
    COMPANIES,
    ROLES,
    login_for,
)
from ml.mvp_integration.cohort import (
    accounts as cohort_accounts,
)
from ml.mvp_integration.smoke import OUTPUT, ROOT


def main():
    path = OUTPUT / "credentials.private.json"
    credentials = (
        json.loads(path.read_text())
        if path.exists()
        else {"password": secrets.token_urlsafe(20)}
    )
    accounts = cohort_accounts()
    with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
        # This helper is limited to the dedicated integration schema.
        if (
            not conn.execute("SELECT current_schema()")
            .fetchone()[0]
            .startswith("mvp_smoke")
        ):
            raise ValueError("test_schema_required")
        columns = {
            row[0]: row[1]
            for row in conn.execute(
                "SELECT column_name,data_type FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='companies'"
            )
        }
        for line in (
            (ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl")
            .read_text()
            .splitlines()
        ):
            profile = json.loads(line)
            if profile["company_id"] not in COMPANIES:
                continue
            values = {"synthetic_u": profile["company_id"]}
            for key, raw in profile["raw"].items():
                field = key.lower()
                if field not in columns or field == "synthetic_u":
                    continue
                if columns[field] == "boolean":
                    values[field] = (
                        True
                        if raw in ("1", "1.0")
                        else False
                        if raw in ("0", "0.0")
                        else None
                    )
                elif columns[field] == "numeric":
                    values[field] = raw or None
                else:
                    values[field] = raw or None
            values["fts_countries"] = profile["derived"]["fts"]["reported_countries"]
            conn.execute(
                sql.SQL(
                    "INSERT INTO companies({}) VALUES({}) ON CONFLICT(synthetic_u) DO NOTHING"
                ).format(
                    sql.SQL(",").join(map(sql.Identifier, values)),
                    sql.SQL(",").join(sql.Placeholder() for _ in values),
                ),
                list(values.values()),
            )
        for login, company, role in accounts:
            if conn.execute("SELECT 1 FROM users WHERE login=%s", (login,)).fetchone():
                continue
            salt = secrets.token_bytes(16)
            digest = hashlib.pbkdf2_hmac(
                "sha256", credentials["password"].encode(), salt, 600000
            )
            encoded = (
                "pbkdf2-sha256$600000$"
                + base64.b64encode(salt).decode().rstrip("=")
                + "$"
                + base64.b64encode(digest).decode().rstrip("=")
            )
            conn.execute(
                """INSERT INTO users(id,login,password_hash,access_role,company_id,business_role)
                VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING""",
                (
                    "usr_" + login,
                    login,
                    encoded,
                    "admin" if company is None else "company_user",
                    company,
                    role,
                ),
            )
    credentials["accounts"] = [login for login, _, _ in accounts]
    path.write_text(json.dumps(credentials, indent=2))
    path.chmod(0o600)
    profiles = {
        p["company_id"]: p
        for p in map(
            json.loads,
            (ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl")
            .read_text()
            .splitlines(),
        )
    }
    public = [
        {
            "id": uid,
            "industry": profiles[uid]["raw"]["MAINOKVED_NAME"],
            "region": profiles[uid]["raw"]["REGION"],
            "roles": [{"role": role, "login": login_for(uid, role)} for role in ROLES],
        }
        for uid in COMPANIES
    ]
    (ROOT / "services/web/src/data/demo-companies.json").write_text(
        json.dumps(public, ensure_ascii=False, indent=2) + "\n"
    )
    print(
        "Local accounts prepared; credentials saved privately. No insights were inserted."
    )


if __name__ == "__main__":
    main()
