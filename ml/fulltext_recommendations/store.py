"""Append-only source versions, exact text and original import manifests."""

import csv
import hashlib
import json
import sqlite3
from pathlib import Path

from ml.semantic_feed_v1.semantic import fingerprint

from .contracts import News


def import_csv(path, directory):
    path, directory = Path(path), Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    original = path.read_bytes()
    manifest = {
        "path": str(path.resolve()),
        "sha256": hashlib.sha256(original).hexdigest(),
    }
    report = path.with_name(path.name + ".report.json")
    if report.exists():
        manifest["parser_report"] = json.loads(report.read_text(encoding="utf-8-sig"))
    added = 0
    with sqlite3.connect(directory / "news.sqlite3") as db:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
            raise ValueError("unsupported_runtime_store_version")
        db.execute("PRAGMA user_version=1")
        db.execute("""CREATE TABLE IF NOT EXISTS versions (
            version_id INTEGER PRIMARY KEY, source_id TEXT NOT NULL,
            news_id TEXT NOT NULL, source_url TEXT NOT NULL,
            source_version TEXT NOT NULL UNIQUE, content_hash TEXT NOT NULL,
            news TEXT NOT NULL, manifest TEXT NOT NULL)""")
        for row in csv.DictReader(
            original.decode("utf-8-sig").splitlines(keepends=True)
        ):
            if row["date_guessed"].lower() not in ("true", "false"):
                raise ValueError("invalid_csv_date_guessed")
            categories = row.get("categories", "")
            try:
                categories = (json.loads(categories) or []) if categories else []
            except ValueError:
                categories = [v for v in categories.split("|") if v]
            news = News(
                schema_version="news-fulltext/1",
                id=row["id"],
                source_id=row["source_id"],
                url=row["url"],
                title=row["title"],
                body=row["body"],
                published_at=row["published_at"],
                date_guessed=row["date_guessed"].lower() == "true",
                categories=categories,
                text_origin=row.get("text_origin") or "unknown",
                fetch_error=row.get("fetch_error", ""),
                lang=row.get("lang") or "ru",
                author=row.get("author", ""),
            ).model_dump()
            prior = db.execute(
                "SELECT source_id,source_url FROM versions WHERE news_id=?",
                (news["id"],),
            ).fetchall()
            if any(p != (news["source_id"], news["url"]) for p in prior):
                raise ValueError("conflicting_source_identity")
            version = fingerprint(news)
            content = fingerprint({k: news[k] for k in ("title", "body")})
            if db.execute(
                "SELECT 1 FROM versions WHERE news_id=? AND content_hash=?",
                (news["id"], content),
            ).fetchone():
                continue
            added += db.execute(
                "INSERT OR IGNORE INTO versions(source_id,news_id,source_url,source_version,content_hash,news,manifest) VALUES(?,?,?,?,?,?,?)",
                (
                    news["source_id"],
                    news["id"],
                    news["url"],
                    version,
                    content,
                    json.dumps(news, ensure_ascii=False),
                    json.dumps({**manifest, "original_row": row}, ensure_ascii=False),
                ),
            ).rowcount
        total = db.execute("SELECT count(*) FROM versions").fetchone()[0]
    return {"added": added, "versions": total, "manifest": manifest}


def publications(directory, *, version_id=None):
    with sqlite3.connect(Path(directory) / "news.sqlite3") as db:
        selection = (
            "version_id IN (SELECT max(version_id) FROM versions GROUP BY source_id,news_id,source_url)"
            if version_id is None
            else "version_id=?"
        )
        return [
            {"version_id": row[0], "source_version": row[1], "news": json.loads(row[2])}
            for row in db.execute(
                "SELECT version_id,source_version,news FROM versions WHERE "
                + selection
                + " ORDER BY version_id",
                () if version_id is None else (version_id,),
            )
        ]
