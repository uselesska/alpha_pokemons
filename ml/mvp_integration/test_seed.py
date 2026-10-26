"""ml-seed on an empty schema: companies, frozen profiles, accounts, bank excerpts."""

import os
from uuid import uuid4

import pytest

from ml.mvp_integration import seed
from ml.mvp_integration.smoke import ROOT


@pytest.fixture
def conn():
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip("TEST_DATABASE_URL is required")
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    schema = "seed_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as admin:
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        isolated = make_conninfo(dsn, options=f"-c search_path={schema},public")
        try:
            with psycopg.connect(isolated, autocommit=True) as conn:
                for path in sorted(
                    (ROOT / "services/go-api/migrations").glob("*.up.sql")
                ):
                    conn.execute(path.read_text(encoding="utf-8"))
                yield conn
        finally:
            admin.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_seed_is_complete_and_idempotent(conn):
    profiles = seed.load_profiles()
    for _ in range(2):
        added = seed.seed_companies(conn, profiles)
        seed.seed_profile_versions(conn, profiles)
        seed.seed_research(conn)
        seed.seed_users(conn, "test-password-123")
    assert added == 0
    assert count(conn, "companies") == len(profiles) == 115
    assert count(conn, "company_profile_versions") == 115
    assert count(conn, "users") == 115 * 5 + 1
    assert count(conn, "research_chunks") > 0
    row = conn.execute(
        "SELECT okved_class, revenue_company > 15e9, fts_countries <> '{}' FROM companies WHERE synthetic_u='U_102920'"
    ).fetchone()
    assert row == ("46", True, True)
    admin = conn.execute(
        "SELECT access_role, company_id FROM users WHERE login='mvp_admin'"
    ).fetchone()
    assert admin == ("admin", None)
    # Chat search finds the bank view on the key rate.
    hits = conn.execute(
        "SELECT source_ref FROM research_chunks WHERE tsv @@ to_tsquery('russian', 'ставка')"
    ).fetchall()
    assert ("alfa:key_rate_0911#p1",) in hits


def test_password_hash_matches_go_format():
    parts = seed.password_hash("test-password-123").split("$")
    assert parts[:2] == ["pbkdf2-sha256", "600000"] and len(parts) == 4
    assert "=" not in parts[2] + parts[3]


def test_okved_levels():
    assert seed.okved_levels("46.38") == ("46", "46.3", "46.38")
    assert seed.okved_levels("1.11") == ("01", "01.1", "01.11")
    assert seed.okved_levels("68") == ("68", None, None)
