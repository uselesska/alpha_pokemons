"""ML-04.2 reproducible offline comparison and a blinded real-pair review packet."""

import gzip
import hashlib
import json
import random
from collections import Counter
from pathlib import Path

from ml.news_events_v1.contracts import NewsEvent
from ml.news_events_v1.pipeline import read_snapshot, write_json

from .matching import load_profiles, rank
from .quality import decide, feature

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name("ml042")


def load():
    news, _ = read_snapshot(ROOT / "data/news-snapshot/news.jsonl")
    records = [
        json.loads(s)
        for s in (ROOT / "ml/.scratch/event-corpus/snapshot-glm/records.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    events = [NewsEvent.model_validate(e) for r in records for e in r["events"]]
    profiles = load_profiles(
        ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl"
    )
    assert len(records) == 727 and len(events) == 424 and len(profiles) == 115
    return {n.id: n for n in news}, events, profiles


def main():
    news, events, profiles = load()
    stats = {
        v: {
            "levels": Counter(),
            "by_type": {},
            "news_per_company": Counter(),
            "reasons": Counter(),
        }
        for v in ("baseline", "economic/2")
    }
    rows = []
    for event in events:
        for profile in profiles:
            old = rank(profile, [event], news)
            d = decide(profile, event, news[event.news_id])
            for f in d["company_evidence"]:
                assert f["source_ref"] == f"profile:{profile['company_id']}:{f['path']}"
                assert f["evidence"]["column"] == f["path"].split(".")[-1]
            row = {
                "news_id": event.news_id,
                "event_id": event.news_id,
                "company_id": profile["company_id"],
                "event_type": event.event_type,
                "baseline_accepted": bool(old),
                "decision": d,
            }
            rows.append(row)
            for version, accepted, level in (
                ("baseline", bool(old), "baseline_candidate" if old else "no_match"),
                ("economic/2", d["accepted"], d["level"]),
            ):
                s = stats[version]
                s["levels"][level] += 1
                t = s["by_type"].setdefault(
                    event.event_type,
                    {
                        "event_count": 0,
                        "feature_coverage": 0,
                        "matched_events": set(),
                        "accepted_pairs": 0,
                        "contributing_rules": Counter(),
                    },
                )
                if profile is profiles[0]:
                    t["event_count"] += 1
                    t["feature_coverage"] += bool(event.tag_evidence)
                if accepted:
                    t["accepted_pairs"] += 1
                    t["matched_events"].add(event.news_id)
                    s["news_per_company"][profile["company_id"]] += 1
                    candidate = old[0] if version == "baseline" else d["candidate"]
                    t["contributing_rules"].update(
                        {
                            f["rule"]
                            for f in candidate["matched_features"]
                            if f["weight"]
                        }
                    )
                elif version != "baseline":
                    s["reasons"].update(d["reason_codes"])
    for s in stats.values():
        for t in s["by_type"].values():
            t["matched_events"] = len(t["matched_events"])
        for p in profiles:
            s["news_per_company"].setdefault(p["company_id"], 0)
        s["zero_match_companies"] = [
            uid for uid, n in s["news_per_company"].items() if not n
        ]
        s["distribution"] = Counter(s["news_per_company"].values())
    assert sum(stats["baseline"]["news_per_company"].values()) == 1470
    directory = ROOT / "ml/.scratch/ml042"
    directory.mkdir(exist_ok=True)
    with gzip.open(directory / "decisions.jsonl.gz", "wt", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    chosen = []
    seen = set()
    rng = random.Random(42)

    def take(predicate, count):
        options = [
            r
            for r in rows
            if predicate(r) and (r["news_id"], r["company_id"]) not in seen
        ]
        rng.shuffle(options)
        for r in options[:count]:
            chosen.append(r)
            seen.add((r["news_id"], r["company_id"]))

    take(lambda r: r["event_type"] == "key_rate", 8)
    take(lambda r: r["decision"]["accepted"] and r["event_type"] == "labour_market", 5)
    take(lambda r: r["baseline_accepted"] and not r["decision"]["accepted"], 10)
    take(lambda r: r["news_id"] == "prime_a561f7468df2", 4)
    take(
        lambda r: (
            r["event_type"] == "commodity_prices" and not r["decision"]["accepted"]
        ),
        5,
    )
    take(
        lambda r: (
            r["event_type"] in ("logistics", "sanctions") and r["baseline_accepted"]
        ),
        4,
    )
    take(lambda r: r["event_type"] == "regulation", 6)
    take(lambda r: r["event_type"] in ("corporate", "inflation", "consumer_demand"), 8)
    assert len(chosen) == 50
    fixtures = json.loads((OUT / "fixtures.json").read_text(encoding="utf-8"))
    for case in fixtures["cases"]:
        identity = (case["news_id"], case["company_id"])
        if identity not in seen:
            chosen.append(
                next(r for r in rows if (r["news_id"], r["company_id"]) == identity)
            )
            seen.add(identity)
    assert 40 <= len(chosen) <= 60
    rng.shuffle(chosen)
    packet = []
    key = []
    by = {e.news_id: e for e in events}
    profiles_by_id = {p["company_id"]: p for p in profiles}
    for i, r in enumerate(chosen, 1):
        e = by[r["news_id"]]
        d = r["decision"]
        case_id = f"P{i:02d}"
        packet.append(
            {
                "case_id": case_id,
                "news_id": r["news_id"],
                "event_id": r["event_id"],
                "company_id": r["company_id"],
                "event": {
                    "title": news[e.news_id].title,
                    "assertion_status": e.assertion_status,
                    "facts": [f.model_dump() for f in e.facts],
                },
                "company_evidence": [
                    feature(profiles_by_id[r["company_id"]], field, "review_context")
                    for field in (
                        "SYNTHETIC_U",
                        "MAINOKVED_CODE",
                        "MAINOKVED_NAME",
                        "REGION",
                        "AMOUNT_WORKERS_FNS_GRADATION",
                        "CL_PRODUCT_LOA_MARK",
                        "CL_PRODUCT_LEA_MARK",
                        "CL_PRODUCT_DEP_MARK",
                        "FTS_FLAG",
                        "FTS_COUNTRY_NAME",
                    )
                ],
                "economic_channel_to_assess": {
                    "key_rate": "Проверьте условный канал нового или переоцениваемого финансирования / размещения депозитов. Флаг продукта не доказывает остаток и условия.",
                    "labour_market": "Проверьте, содержит ли событие конкретную применимую работодателю меру, а не общую статистику или мнение.",
                    "regulation": "Проверьте, совпадает ли подтверждённая деятельность и статус компании с кругом адресатов правила.",
                    "commodity_prices": "Проверьте товарную, договорную и ценовую экспозицию компании; общей отраслевой близости недостаточно.",
                    "corporate": "Проверьте идентичность компании и названной в событии организации.",
                }.get(
                    e.event_type,
                    "Проверьте конкретный экономический канал между цитатой события и подтверждёнными признаками компании.",
                ),
                "missing_conditions_to_check": [
                    "Юрисдикция и точный круг адресатов события",
                    "Подтверждённая операционная/товарная/финансовая экспозиция",
                    "Даты, модальность и неизвестные условия; источник не доказывает знак или размер эффекта",
                ],
                "human_decision": None,
                "reviewer": None,
                "notes": "",
            }
        )
        key.append(
            {
                "case_id": case_id,
                "baseline_accepted": r["baseline_accepted"],
                "automatic_decision": d,
                "label_provenance": "AI/rule-assisted development output; NOT independent human",
            }
        )
    write_json(
        OUT / "review-packet.json",
        {
            "status": "UNREVIEWED; blinded main packet, no machine verdicts",
            "instructions": "Reviewer chooses direct/conditional/thematic/no_match and cites evidence. Do not open review-key.json before recording independent decisions.",
            "pairs": packet,
        },
    )
    write_json(
        OUT / "review-key.json",
        {"warning": "UNBLINDING: machine decisions only, not human gold", "pairs": key},
    )
    lines = [
        f"# Blind review — {len(packet)} real Event × Company pairs",
        "",
        "Не открывайте review-key.json до фиксации собственных решений. Direct / Conditional / Thematic / No Match — не вероятности. Поля reviewer, human_decision и notes в review-packet.json оставлены пустыми.",
        "",
    ]
    for p in packet:
        lines += [
            f"## {p['case_id']} · {p['news_id']} × {p['company_id']}",
            p["event"]["title"],
            f"Модальность: {p['event']['assertion_status']}",
            "",
        ]
        lines += [f"> {f['quote']} ({f['field']})" for f in p["event"]["facts"]]
        lines += [
            "",
            "Признаки компании и provenance (полный SHA256 в review-packet.json):",
            "| Признак | Значение | Source ref | CSV / строка / колонка |",
            "|---|---|---|---|",
            *[
                f"| {f['path']} | {str(f['value']).replace('|', '/')} | {f['source_ref']} | {f['evidence']['file']} / {f['evidence']['source_row']} / {f['evidence']['column']} |"
                for f in p["company_evidence"]
            ],
            p["economic_channel_to_assess"],
            "Проверить: " + "; ".join(p["missing_conditions_to_check"]),
            "",
            "Решение: ____ · Обоснование: ____ · Reviewer: ____",
            "",
        ]
    (OUT / "review-packet.md").write_text("\n".join(lines), encoding="utf-8")
    hashes = {
        str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [
            ROOT / "data/news-snapshot/news.jsonl",
            ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl",
            ROOT / "ml/.scratch/event-corpus/snapshot-glm/records.jsonl",
        ]
    }
    write_json(
        OUT / "quality-results.json",
        {
            "baseline_commit": "9b80912",
            "events": 424,
            "companies": 115,
            "pairs": len(rows),
            "llm_calls": 0,
            "versions": stats,
            "source_hashes": hashes,
            "review_status": f"{len(packet)}pairs prepared, no independent human labels; no measured precision/recall",
            "direct_matches": "No verified entity identity links in this anonymous cohort; direct remains0",
        },
    )
    print(
        json.dumps(
            {
                v: {
                    "accepted": sum(s["news_per_company"].values()),
                    "levels": s["levels"],
                    "zero_match_companies": len(s["zero_match_companies"]),
                }
                for v, s in stats.items()
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
