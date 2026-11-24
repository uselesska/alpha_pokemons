"""Seeded sample of saved real events for a fresh Light run, before any response is seen.

Source: saved fulltext extraction (corpus-ml063a-final). The old `subject` is a
description, while CorpusEvent requires a verbatim subject. The subject is replaced
by the longest word-bounded fragment it shares with the event's own quotes; facts,
offsets and modality are not changed. Every replacement is listed in the output,
not applied silently. Events whose subject shares no such fragment are skipped and
counted. Articles of the 24 November pilot are excluded.
"""

import argparse
import json
import random
import re
import sqlite3
from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from ml.eval.scripts.compare_saved_discovery import translate

WORD = re.compile(r"\w[\w-]*", re.UNICODE)
SKIP_MODALITY = {"opinion", "uncertain"}
# Fixed before any response: Light targets economic events, not "other"/"unknown".
SKIP_TYPES = {"other", "unknown"}


STOP = {
    "более",
    "менее",
    "чем",
    "итогам",
    "года",
    "году",
    "годов",
    "квартал",
    "квартала",
    "третий",
    "второй",
    "первый",
    "четвертый",
    "января",
    "сентября",
    "октября",
    "ноября",
    "декабря",
    "компании",
    "компания",
    "рублей",
    "трлн",
    "млрд",
    "млн",
}


MONTH = re.compile(
    r"^(?:январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)",
    re.IGNORECASE,
)


def content_words(fragment):
    return [
        w
        for w in WORD.findall(fragment)
        if len(w) >= 4
        and w.isalpha()
        and w.casefold() not in STOP
        and not MONTH.match(w)
    ]


def verbatim_subject(subject, quotes):
    """Most informative run of the subject's words found word-bounded in a quote.

    Informative = content words (letters, 4+, not dates/units). Ties: longer text.
    """
    words = WORD.findall(subject)
    text = "\n".join(quotes)
    best, best_key = None, (0, 0)
    for size in range(len(words), 0, -1):
        for start in range(len(words) - size + 1):
            phrase = r"\W+".join(map(re.escape, words[start : start + size]))
            found = re.search(r"(?<!\w)" + phrase + r"(?!\w)", text, re.IGNORECASE)
            if not found:
                continue
            key = (len(content_words(found.group(0))), len(found.group(0)))
            if key > best_key:
                best, best_key = found.group(0), key
    return best if best_key[0] >= 1 else None


def select(database, excluded_articles, *, size, seed, run_id="corpus-ml063a-final"):
    connection = sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)
    counts, eligible = Counter(), []
    for (raw,) in connection.execute(
        "SELECT record FROM items WHERE run_id=? AND record IS NOT NULL ORDER BY position",
        (run_id,),
    ):
        record = json.loads(raw)
        if record["news"]["id"] in excluded_articles:
            counts["excluded_pilot_article"] += len(record.get("events", []))
            continue
        for event in record.get("events", []):
            counts["events"] += 1
            if not event["facts"] or event["assertion_status"] in SKIP_MODALITY:
                counts["skipped_no_facts_or_opinion"] += 1
                continue
            if event["event_type"] in SKIP_TYPES:
                counts["skipped_non_economic_type"] += 1
                continue
            projected = verbatim_subject(
                event["subject"], [f["quote"] for f in event["facts"]]
            )
            if not projected:
                counts["skipped_no_verbatim_subject"] += 1
                continue
            try:
                corpus_event = translate(record, {**event, "subject": projected})
            except ValidationError:
                counts["skipped_invalid"] += 1
                continue
            eligible.append(
                (
                    record["news"]["id"],
                    corpus_event,
                    {
                        "event_id": event["event_id"],
                        "original_subject": event["subject"],
                        "verbatim_subject": projected,
                        "event_type": event["event_type"],
                        "modality": event["assertion_status"],
                        "title": record["news"]["title"],
                    },
                )
            )
    connection.close()
    counts["eligible"] = len(eligible)
    # One event per article; seeded choice of articles, then of their events.
    rng = random.Random(seed)
    by_article = {}
    for article, event, note in sorted(eligible, key=lambda x: x[1].event_id):
        by_article.setdefault(article, []).append((event, note))
    articles = rng.sample(sorted(by_article), min(size, len(by_article)))
    chosen = [rng.choice(by_article[a]) for a in articles]
    return chosen, counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument(
        "--pilot-inputs",
        type=Path,
        action="append",
        required=True,
        help="Earlier inputs whose articles are excluded; repeatable",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--size", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20261124)
    args = parser.parse_args()
    pilot = [e for path in args.pilot_inputs for e in json.loads(path.read_text())]
    excluded = set()
    for event in pilot:
        for ref in event["source_refs"]:
            source = ref["source"]
            excluded.add(source.get("id") or source["source_id"])
    # Old fulltext articles are identified by news id = <source_id>_<hash>.
    excluded |= {e["event_id"].split(":")[0] for e in pilot}
    chosen, counts = select(args.database, excluded, size=args.size, seed=args.seed)
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "inputs.private.json").write_text(
        json.dumps([e.model_dump() for e, _ in chosen], ensure_ascii=False, indent=1)
    )
    (args.output / "selection.json").write_text(
        json.dumps(
            {
                "schema_version": "fresh-event-selection/1",
                "seed": args.seed,
                "size": args.size,
                "counts": counts,
                "subject_projection": "longest word-bounded fragment of the saved subject found in its own quotes",
                "events": [note for _, note in chosen],
                "excluded_articles": sorted(excluded),
            },
            ensure_ascii=False,
            indent=1,
        )
    )
    print(json.dumps({"selected": len(chosen), "counts": counts}, ensure_ascii=False))
