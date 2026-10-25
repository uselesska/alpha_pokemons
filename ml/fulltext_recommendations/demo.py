"""Read-only saved results and explicit offline replay for the local Inspector."""

import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from typing import get_args

from ml.business_analysis_v1.contracts import Role
from ml.event_corpus_v1.locking import writer_lock
from ml.semantic_feed_v1.semantic import fingerprint

from . import PREPARED_PIPELINE_VERSION, discover, run, validate_candidate
from .__main__ import LocalContext
from .contracts import Input, News
from .diagnose import diagnose
from .inference import ROOT, STORAGE, Inference
from .store import publications

ROLES = get_args(Role)


class DemoService:
    def __init__(
        self,
        *,
        news_dir=ROOT / ".scratch/live-news",
        profiles_path=ROOT / "company_profiles_v1/results/company_profiles.jsonl",
        trace_dirs=None,
        storage=STORAGE,
    ):
        self.news_dir = Path(news_dir)
        self.storage = Path(storage)
        self.trace_dirs = tuple(
            Path(path)
            for path in (
                trace_dirs
                if trace_dirs is not None
                else [
                    STORAGE / "traces",
                    ROOT / ".scratch/ml062/traces",
                    ROOT / ".scratch/ml063/traces",
                ]
            )
        )
        self.profiles = {
            profile["company_id"]: profile
            for profile in map(
                json.loads, Path(profiles_path).read_text(encoding="utf-8").splitlines()
            )
        }

    def _item(
        self, company_id, role, news_id, version_id, pipeline_version, versions=None
    ):
        if role not in ROLES or company_id not in self.profiles:
            raise ValueError("unknown_company_or_role")
        if version_id is not None and (type(version_id) is not int or version_id < 1):
            raise ValueError("invalid_news_version")
        path = (self.news_dir / "news.sqlite3").resolve()
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
            if version_id is None:
                row = db.execute(
                    "SELECT version_id,news FROM versions WHERE news_id=? ORDER BY version_id DESC LIMIT 1",
                    (news_id,),
                ).fetchone()
            else:
                row = db.execute(
                    "SELECT version_id,news FROM versions WHERE version_id=? AND news_id=?",
                    (version_id, news_id),
                ).fetchone()
        if row is None:
            raise ValueError("unknown_news_version")
        profile = self.profiles[company_id]
        versions = versions or {}
        return Input(
            schema_version="recommendation-input/1",
            job_id=1,
            company_id=company_id,
            role=role,
            pipeline_version=pipeline_version,
            news_input_version_id=row[0],
            company_profile_version_id=versions.get("company_profile_version_id", 1),
            profile_schema_version=versions.get(
                "profile_schema_version", profile["schema_version"]
            ),
            company_profile=profile,
            news=News.model_validate_json(row[1]),
        )

    @staticmethod
    def _company(profile):
        return {
            "id": profile["company_id"],
            "industry": profile["raw"].get("MAINOKVED_NAME", ""),
            "region": profile["raw"].get("REGION", ""),
        }

    @staticmethod
    def _news(news, version_id):
        return {
            "id": news.id,
            "title": news.title,
            "published_at": news.published_at,
            "source_id": news.source_id,
            "url": news.url,
            "body_chars": len(news.body),
            "text_origin": news.text_origin,
            "news_input_version_id": version_id,
        }

    def _entries(self):
        entries = {}
        invalid = 0
        paths = {
            path for directory in self.trace_dirs for path in directory.glob("*.json")
        }
        for path in sorted(paths):
            try:
                trace = json.loads(path.read_text(encoding="utf-8"))
                if not trace.get("schema_version", "").startswith("fulltext-trace/"):
                    continue
                versions = trace["input_versions"]
                item = self._item(
                    trace["company_id"],
                    trace["role"],
                    trace["news_id"],
                    versions["news_input_version_id"],
                    trace["pipeline_version"],
                    versions,
                )
                expected = fingerprint(item.model_dump(exclude={"job_id"}))
                if trace["input_fingerprint"] != expected:
                    raise ValueError("trace_input_identity_mismatch")
                output = trace["output"]
                if output["outcome"] not in (
                    "candidate",
                    "not_relevant",
                    "insufficient_data",
                ):
                    raise ValueError("invalid_trace_outcome")
                if output["outcome"] == "candidate":
                    validate_candidate(output["candidate"], item)
                    payload = output["candidate"]["ml_payload"]
                    if payload["source_version"] != fingerprint(item.news.model_dump()):
                        raise ValueError("trace_source_version_mismatch")
                trace_id = fingerprint(trace)
                entries[trace_id] = {
                    "trace_id": trace_id,
                    "trace": trace,
                    "news": self._news(item.news, item.news_input_version_id),
                    "company": self._company(item.company_profile),
                    "role": item.role,
                    "diagnostic": diagnose(trace),
                    "modified_at": path.stat().st_mtime,
                    "offline_command": (
                        "python -X utf8 -m ml.fulltext_recommendations "
                        f"--company {item.company_id} --role {item.role} --news-id {item.news.id} "
                        f"--pipeline-version {item.pipeline_version}"
                    ),
                }
            except (ValueError, KeyError, TypeError, OSError, sqlite3.Error):
                invalid += 1
        return entries, invalid

    def catalog(self, company_id=None, role="cfo"):
        if role not in ROLES:
            raise ValueError("unknown_role")
        entries, invalid = self._entries()
        if company_id is None:
            company_id = next(
                (
                    entry["company"]["id"]
                    for entry in entries.values()
                    if entry["diagnostic"]["outcome"] == "candidate"
                ),
                next(iter(self.profiles), None),
            )
        if company_id not in self.profiles:
            raise ValueError("unknown_company")
        latest = {}
        for entry in sorted(entries.values(), key=lambda value: value["modified_at"]):
            trace = entry["trace"]
            if (trace["company_id"], trace["role"]) != (company_id, role):
                continue
            key = (
                trace["news_id"],
                trace["pipeline_version"],
                trace["input_versions"]["news_input_version_id"],
                trace["input_versions"]["company_profile_version_id"],
            )
            latest[key] = {
                **entry["news"],
                **entry["diagnostic"],
                "trace_id": entry["trace_id"],
                "company_id": company_id,
                "role": role,
                "pipeline_version": trace["pipeline_version"],
                "verification_status": "review_required"
                if trace["output"]["outcome"] == "candidate"
                else None,
            }
        news = []
        for row in publications(self.news_dir):
            source = News.model_validate(row["news"])
            news.append(
                {
                    **self._news(source, row["version_id"]),
                    "reasons": discover(
                        self.profiles[company_id],
                        source,
                        version="fulltext-discovery/2",
                    ),
                }
            )
        return {
            "company_id": company_id,
            "role": role,
            "roles": list(ROLES),
            "companies": [self._company(profile) for profile in self.profiles.values()],
            "news": sorted(news, key=lambda value: value["published_at"], reverse=True),
            "saved_cases": list(latest.values()),
            "invalid_saved_trace_count": invalid,
            "default_pipeline_version": PREPARED_PIPELINE_VERSION,
            "offline_only": True,
        }

    def trace(self, trace_id):
        if not isinstance(trace_id, str) or not re.fullmatch(r"[0-9a-f]{64}", trace_id):
            raise ValueError("invalid_trace_id")
        entries, _ = self._entries()
        if trace_id not in entries:
            raise ValueError("unknown_trace")
        return {
            key: value
            for key, value in entries[trace_id].items()
            if key != "modified_at"
        }

    def replay(self, data):
        allowed = {
            "company_id",
            "role",
            "news_id",
            "news_input_version_id",
            "pipeline_version",
        }
        if not isinstance(data, dict) or set(data) - allowed:
            raise ValueError("offline_replay_fields_only")
        item = self._item(
            data["company_id"],
            data["role"],
            data["news_id"],
            data.get("news_input_version_id"),
            data.get("pipeline_version", PREPARED_PIPELINE_VERSION),
        )
        inference = Inference(LocalContext(120), live=False, storage=self.storage)
        try:
            output, trace = run(item, inference)
            if output["outcome"] == "candidate":
                validate_candidate(output["candidate"], item)
            trace_id = fingerprint(trace)
            directory = self.storage / "traces"
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / (trace_id + ".json")
            with writer_lock(path.with_suffix(".guard")):
                if path.exists():
                    if (
                        fingerprint(json.loads(path.read_text(encoding="utf-8")))
                        != trace_id
                    ):
                        raise ValueError("trace_integrity_error")
                else:
                    temporary = None
                    try:
                        with tempfile.NamedTemporaryFile(
                            mode="w", encoding="utf-8", dir=directory, delete=False
                        ) as handle:
                            temporary = Path(handle.name)
                            json.dump(trace, handle, ensure_ascii=False, indent=2)
                            handle.flush()
                            os.fsync(handle.fileno())
                        os.replace(temporary, path)
                    finally:
                        if temporary is not None and temporary.exists():
                            temporary.unlink()
            return {
                "output": output["outcome"],
                "trace_id": trace_id,
                "diagnostic": diagnose(trace),
                "receipts": inference.receipts,
                "offline_only": True,
            }
        except (ValueError, KeyError, TypeError, OSError) as error:
            code = (
                str(error)
                if type(error) is ValueError and str(error).replace("_", "").isalnum()
                else "offline_replay_failed"
            )
            return {
                "output": "insufficient_data",
                "trace_id": None,
                "diagnostic": {
                    "stage": "cache_or_processing",
                    "reason_codes": [code],
                    "missing_evidence": [],
                },
                "receipts": inference.receipts,
                "offline_only": True,
            }
        finally:
            inference.close()
