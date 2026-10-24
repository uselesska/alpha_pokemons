"""Small DB-API store: SQLite demo and the existing PostgreSQL backend schema."""

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

CANDIDATES_SQL = Path(__file__).with_name("candidates.sql").read_text(encoding="utf-8")


class Store:
    def __init__(self, url):
        self.sqlite = url.startswith("sqlite:///")
        if self.sqlite:
            path = url.removeprefix("sqlite:///")
            if path != ":memory:":
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(path, isolation_level=None, timeout=10)
            self.db.row_factory = sqlite3.Row
            self.db.execute("PRAGMA foreign_keys=ON")
            self.transient_errors = (sqlite3.OperationalError,)
        elif url.startswith(("postgres://", "postgresql://")):
            import psycopg
            from psycopg.rows import dict_row

            self.db = psycopg.connect(url, autocommit=True, row_factory=dict_row)
            self.transient_errors = (
                psycopg.OperationalError,
                psycopg.errors.SerializationFailure,
                psycopg.errors.DeadlockDetected,
            )
        else:
            raise ValueError("DATABASE_URL must use sqlite:/// or postgresql://")

    def execute(self, sql, params=()):
        return self.db.execute(sql if self.sqlite else sql.replace("?", "%s"), params)

    @contextmanager
    def transaction(self):
        self.execute("BEGIN IMMEDIATE" if self.sqlite else "BEGIN")
        try:
            yield
            self.execute("COMMIT")
        except BaseException:
            self.execute("ROLLBACK")
            raise

    def now(self):
        value = self.execute("SELECT CURRENT_TIMESTAMP AS now").fetchone()["now"]
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value

    def json(self, value):
        if self.sqlite:
            return json.dumps(value, ensure_ascii=False, sort_keys=True)
        from psycopg.types.json import Jsonb

        return Jsonb(value)

    def initialize(self):
        if not self.sqlite:
            raise ValueError(
                "PostgreSQL schema belongs to Back-1; apply reviewed migrations first"
            )
        with self.transaction():
            for sql in (
                Path(__file__)
                .with_name("sqlite.sql")
                .read_text(encoding="utf-8")
                .split(";")
            ):
                if sql.strip():
                    self.execute(sql)
            self.execute(CANDIDATES_SQL)

    def close(self):
        self.db.close()
