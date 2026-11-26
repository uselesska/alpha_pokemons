"""Bank position from the committed excerpt file (data/alfa-research/excerpts.json).

Used when the private visually reviewed transcriptions (ml/.scratch) are absent,
so a clean checkout still grounds bank_view in the case materials. Same topic
routing (event type plus topics named in the facts), recency per claim_key and
ranking as reviewed_v2; provenance is the
document id and page from catalog.json, not PDF hashes.
"""

import calendar
import json
from datetime import date

from ml.business_analysis_v1.contracts import Evidence

from . import ROOT
from .reviewed_v2 import required_overlap, terms, topics_for

VERSION = "alfa-curated-excerpts/1"
EXCERPTS = ROOT / "data/alfa-research/excerpts.json"


def available(meta):
    """Month-only dates are conservatively available after that month ends."""
    value = meta["date"]
    if len(value) == 7:
        value += f"-{calendar.monthrange(int(value[:4]), int(value[5:]))[1]:02d}"
    return value


def retrieve(event, published_at, *, path=EXCERPTS, catalog=None):
    if not path.exists():
        return []
    catalog = catalog or json.loads(
        (ROOT / "data/alfa-research/catalog.json").read_text(encoding="utf-8")
    )
    metadata = {item["id"]: item for item in catalog["items"]}
    record = json.loads(path.read_text(encoding="utf-8"))
    if record["schema_version"] != VERSION:
        raise ValueError("unsupported_bank_excerpt_version")
    query = " ".join(f["quote"] for f in event["facts"]) + " " + event["subject"]
    typed, topics = topics_for(event, query)
    candidates = []
    for excerpt in record["excerpts"]:
        meta = metadata[excerpt["document_id"]]
        if not excerpt["topics"] or not set(excerpt["topics"]) <= set(meta["topics"]):
            raise ValueError("bank_excerpt_topics_mismatch")
        if not 1 <= excerpt["page"] <= meta["pages"]:
            raise ValueError("bank_provenance_mismatch")
        if not topics.intersection(excerpt["topics"]) or meta["stale"]:
            continue
        if date.fromisoformat(available(meta)) > date.fromisoformat(published_at[:10]):
            continue
        need = required_overlap(typed, excerpt["topics"])
        candidates.append((available(meta), excerpt, meta, need))
    # Only the newest view per claim: an older forecast is superseded, not repeated.
    newest = {}
    for day, excerpt, _, _ in candidates:
        newest[excerpt["claim_key"]] = max(day, newest.get(excerpt["claim_key"], ""))
    matches = []
    for day, excerpt, meta, need in candidates:
        if day != newest[excerpt["claim_key"]]:
            continue
        overlap = len(terms(query).intersection(terms(excerpt["quote"])))
        if overlap < need:
            continue
        ref = f"alfa:{meta['id']}#p{excerpt['page']}"
        evidence = Evidence(
            id=ref,
            kind="bank",
            text=excerpt["quote"],
            assertion_status=excerpt["assertion_status"],
            source={
                "ref": ref,
                "document_id": meta["id"],
                "title": meta["title"],
                "file": meta["file"],
                "page": excerpt["page"],
                "date": meta["date"],
                "date_precision": "month" if len(meta["date"]) == 7 else "day",
                "context_version": VERSION,
                "historical": True,
                "stale": False,
                "claim_key": excerpt["claim_key"],
                "review_method": "Manual transcription of a short excerpt from the case PDF",
                "interpretation": "Historical source-date view; not current forecast, news fact or company exposure.",
            },
        )
        matches.append((overlap, day, evidence))
    result, seen = [], set()
    for _, _, evidence in sorted(matches, key=lambda m: (m[0], m[1]), reverse=True):
        if evidence.id not in seen:
            result.append(evidence)
            seen.add(evidence.id)
        if len(result) == 2:
            break
    return result
