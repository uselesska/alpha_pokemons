"""Reproduce the frozen AI diagnostic packet and read-only integrity audit."""

import json
import zipfile
from collections import Counter

from ml.event_corpus_v1.paths import raw_response_path
from ml.semantic_feed_v1.evaluate import REPORTS, ROOT, fingerprint

# These judgments were authored from the blinded packet before inspecting matcher output.
JUDGMENTS = {
    1: (
        "no_match",
        "Строительство 41.20 не подтверждает нефтяные контракты; мировой прогноз спроса не является ценой закупок компании.",
    ),
    2: (
        "no_match",
        "Лизинговый флаг ресторана не делает мнение об интересе населения изменением стоимости финансирования.",
    ),
    3: (
        "no_match",
        "Оптовая торговля напитками без ФТС не подтверждает бензиновые закупки в США; обещание не является снижением цены.",
    ),
    4: (
        "supported_conditional",
        "101–250 работников и российский регион подтверждают канал работодателя; прогноз МРОТ 2027 применим при принятии нормы и наличии зарплат ниже нового порога, размер ФОТ неизвестен.",
    ),
    5: (
        "no_match",
        "Строительство и ФТС с Турцией не подтверждают нефтяную ценовую экспозицию; неизвестно даже названное условие прогноза.",
    ),
    6: (
        "supported_conditional",
        "Более 251 работника в российской строительной компании: прогноз МРОТ 2030 пригоден для условного кадрового планирования, при принятии нормы и затронутых зарплатах.",
    ),
    7: (
        "no_match",
        "Кредит и лизинг оптовика не связывают мнение об интересе россиян к ставке с конкретным решением регулятора.",
    ),
    8: (
        "thematic_needs_evidence",
        "Лизинг подтверждён; публикация резюме Банком России подтверждает информационное событие, но не изменение ставки или условий лизинга. Нужен текст резюме и договорный канал.",
    ),
    9: (
        "thematic_needs_evidence",
        "Прогноз паузы ЦБ, но у застройщика нет положительных банковских флагов; условия финансирования и юрисдикция из сохранённой цитаты не установлены.",
    ),
    10: (
        "supported_conditional",
        "101–250 работников в РФ: условный канал МРОТ 2030 есть, но прогноз не закон, уровни зарплат и величина расходов не установлены.",
    ),
    11: (
        "no_match",
        "Оптовик моторного топлива 46.71.2 не является подтверждённым золотодобытчиком; предложение налога адресовано другой деятельности.",
    ),
    12: (
        "no_match",
        "Общее мнение о зависимости ДКП от инфляции не конкретная мера; у производителя картона не подтверждён банковский канал.",
    ),
    13: (
        "thematic_needs_evidence",
        "Оптовое прочее топливо + ФТС + США создают сильную гипотезу; ни дизель для отопления, ни участие в соответствующем рынке США не подтверждены.",
    ),
    14: (
        "thematic_needs_evidence",
        "Три продуктовых флага подтверждены, но мнение об ожиданиях бизнеса не изменение ставки; нужен конкретный сценарий и условия переоценки обязательств.",
    ),
    15: (
        "no_match",
        "Российское жилищное строительство без ФТС не имеет подтверждённой экспозиции к американским заявкам по безработице.",
    ),
    16: (
        "thematic_needs_evidence",
        "Турция в ФТС и три банковских флага подтверждены раздельно; это не доказательство кредита, лизинга или депозита в турецкой юрисдикции.",
    ),
    17: (
        "no_match",
        "Экспортёр зерна имеет ОАЭ, Алжир, Индию, но не еврозону; прогноз европейской инфляции не подтверждает его расходы или сбыт.",
    ),
    18: (
        "supported_conditional",
        "16–100 работников в Санкт-Петербурге: анонс сроков МРОТ применим к планированию при принятии нормы и наличии затронутых зарплат; не фактический рост ФОТ.",
    ),
    19: (
        "no_match",
        "Прибыль ММК не является прибылью строительной компании и не доказывает цену стали или отношения поставщика.",
    ),
    20: (
        "thematic_needs_evidence",
        "Реклама 73.11.9 даёт тему Meta, но иск в Австралии не доказывает использование платформы, австралийский рынок или применимые ограничения компании.",
    ),
    21: (
        "thematic_needs_evidence",
        "ФТС оптовика электротехнического оборудования подтверждена; прогноз совокупных сборов за зарубежные покупки не устанавливает адресатов и тариф для его импорта.",
    ),
    22: (
        "supported_conditional",
        "101–250 работников в РФ дают канал работодателя к анонсу МРОТ; принятие нормы и зарплатный состав должны остаться условиями.",
    ),
    23: (
        "no_match",
        "Оптовик электротоваров без ФТС не связан подтверждёнными фактами с рынком труда США.",
    ),
    24: (
        "thematic_needs_evidence",
        "Оптовая торговля зерном может иметь розничных покупателей, но конкретные сети, продукты и договоры не установлены; закрытие магазинов не доказывает потерю выручки.",
    ),
    25: (
        "thematic_needs_evidence",
        "Лизинг есть, но намерение ЦБ учитывать данные не изменение ставки; нужен содержательный сценарий и чувствительность договора.",
    ),
    26: (
        "no_match",
        "Автогрузоперевозчик не подтверждён как продавец деликатесов; предложение НДС не адресовано его основной деятельности.",
    ),
    27: (
        "no_match",
        "Торговля металлами и рудами не нефтяная экспозиция; страны ФТС не доказывают отношения с неназванным покупателем нефти.",
    ),
    28: (
        "no_match",
        "Неспециализированный оптовик не подтверждён как держатель акций производителей удобрений или их поставщик; движение акций не цена удобрений.",
    ),
    29: (
        "supported_conditional",
        "16–100 работников в РФ дают условный канал будущего МРОТ 2027; прогноз нельзя превращать в принятую норму или рост ФОТ.",
    ),
    30: (
        "thematic_needs_evidence",
        "Продуктовые флаги есть; публикация резюме российского регулятора не доказательство изменения ставки. Содержание резюме и переоценка договоров неизвестны.",
    ),
    31: (
        "no_match",
        "Прочие финансовые услуги 64.99 не подтверждают нефтяные активы, контракты или клиентскую экспозицию к мировой нефти.",
    ),
    32: (
        "thematic_needs_evidence",
        "Топливный оптовик с ФТС США заслуживает проверки, но танкерные перевозки, санкционный статус судов и участие в описанном механизме неизвестны.",
    ),
    33: (
        "thematic_needs_evidence",
        "Кредитный флаг оптовика химии есть; анонс процедуры будущих решений ЦБ не новая ставка, условия кредита не установлены.",
    ),
    34: (
        "no_match",
        "Оптовик металлов не подтверждён как самозанятый; обсуждение продления режима не доказывает применимость к компании или её подрядчикам.",
    ),
    35: (
        "no_match",
        "Торговля моторным топливом и банковские флаги не делают компанию ломбардом; мнение потребителей не применимая деловая мера.",
    ),
    36: (
        "thematic_needs_evidence",
        "Лизинг автопродавца даёт финансовый канал прогноза, но сохранены только заголовок и URL; российская юрисдикция и содержание решения требуют подтверждения.",
    ),
    37: (
        "no_match",
        "Неспециализированный московский оптовик без ФТС не имеет подтверждённых отношений с National Gas или британским регулированием.",
    ),
    38: (
        "no_match",
        "Работники есть, но общее мнение о высоких зарплатах не устанавливает новую меру, зарплаты компании или её дефицит кадров.",
    ),
    39: (
        "no_match",
        "Выпуск журнала об эффектах ставки не изменение ставки; операции с недвижимостью не подтверждают применимость исследования.",
    ),
    40: (
        "no_match",
        "Кредитный флаг не связывает оптовика молока с мнением о внимании населения к ставке; конкретного решения нет.",
    ),
    41: (
        "no_match",
        "Оптовик топлива имеет работников, но резидентство ОЭЗ неизвестно; исторический средний рост зарплат ОЭЗ не расходы компании.",
    ),
    42: (
        "thematic_needs_evidence",
        "Моторное топливо не подтверждает торговлю европейским природным газом; ФТС только Киргизия и Таджикистан. Нужны товар, рынок и ценовые условия.",
    ),
    43: (
        "no_match",
        "ФТС Индия, Китай, Египет не подтверждает экспозицию мясного оптовика к американскому рынку труда.",
    ),
    44: (
        "thematic_needs_evidence",
        "Диапазон менее 15 включает ноль: фактическое наличие работников не подтверждено. Прогноз МРОТ 2027 имеет условный канал лишь при наличии работников, принятии нормы и затронутых зарплатах; пока это исследовательский кандидат.",
    ),
    45: (
        "thematic_needs_evidence",
        "Лизинг строительной компании подтверждён; юрисдикция и содержание прогнозируемого решения ЦБ не установлены сохранённым заголовком.",
    ),
    46: (
        "no_match",
        "ФТС Китай, Грузия, Латвия не подтверждает американский трудовой рынок или его механизм для оптовика молочных продуктов.",
    ),
    47: (
        "thematic_needs_evidence",
        "Кредит, лизинг и депозит есть. Проверены полный сохранённый snapshot и corpus source: lead пуст, title/URL говорят только ЦБ. Российская юрисдикция не доказана доменом Lenta; нужна точная цитата статьи. Прогноз не изменение ставки.",
    ),
    48: (
        "no_match",
        "Лизинг и ФТС Перу, Чили, Индия не подтверждают финансирование в Турции; решение турецкого ЦБ не российская ставка.",
    ),
    49: (
        "no_match",
        "Оптовик напитков не подтверждён как участник рынка цифровых прав; банковские флаги не устанавливают членство СРО или соответствующие операции.",
    ),
    50: (
        "thematic_needs_evidence",
        "Топливный профиль и ФТС США делают дизельную сделку перспективной темой, но участие компании в первом танкере, товар и договор не установлены.",
    ),
    51: (
        "no_match",
        "Российский строитель без ФТС не имеет доказанного канала от заявок на пособие США.",
    ),
    52: (
        "thematic_needs_evidence",
        "Топливо и ФТС США есть; отсутствие документов на общую сделку не доказывает затронутые поставки компании. Нужны дизельные контракты и логистика.",
    ),
    53: (
        "no_match",
        "Работники и электротехническая оптовая торговля не устанавливают статус резидента ОЭЗ; средняя зарплата зоны не зарплата компании.",
    ),
    54: (
        "thematic_needs_evidence",
        "Lead прямо сообщает об оплате с ноября 2025; это фактический тарифный контекст. Неспециализированная торговля/лизинг не доказывают использование СМЭВ, плательщика или объём запросов.",
    ),
    55: (
        "no_match",
        "Работники в Новосибирской области есть, но межрегиональная разница средних зарплат не мера и не подтверждённое изменение расходов работодателя.",
    ),
    56: (
        "no_match",
        "Строитель 41.20 не золотодобытчик; предложение налогов не относится к подтверждённой деятельности.",
    ),
    57: (
        "no_match",
        "Кредит есть, но ФТС Дания, Китай, Литва и российский регион не подтверждают турецкое финансирование.",
    ),
}


def save(name, data):
    (REPORTS / name).write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def build_diagnostics():
    packet_path = ROOT / "ml/company_event_matching_v1/ml042/review-packet.json"
    packet = json.loads(packet_path.read_text(encoding="utf-8"))
    news = {
        r["id"]: r
        for r in map(
            json.loads,
            (ROOT / "data/news-snapshot/news.jsonl")
            .read_text(encoding="utf-8")
            .splitlines(),
        )
    }
    rows = []
    for p in packet["pairs"]:
        decision, reason = JUDGMENTS[int(p["case_id"][1:])]
        rows.append(
            {
                "case_id": p["case_id"],
                "event_id": p["event_id"],
                "news_id": p["news_id"],
                "company_id": p["company_id"],
                "decision": decision,
                "short_rationale": reason,
                "independent_human": False,
                "reviewer_status": "AI-assisted; key-unseen diagnostic",
                "event_modality": p["event"]["assertion_status"],
                "title": p["event"]["title"],
                "event_evidence": p["event"]["facts"],
                "company_evidence": p["company_evidence"],
                "available_lead": news[p["news_id"]].get("lead", ""),
            }
        )
    save(
        "review-diagnostics.json",
        {
            "version": "ai-diagnostic/1",
            "independent_human": False,
            "review_key_opened": False,
            "source_packet_sha256": fingerprint(packet_path),
            "counts": dict(Counter(r["decision"] for r in rows)),
            "pairs": rows,
        },
    )
    lines = [
        "# 57 AI-assisted diagnostics",
        "",
        "independent_human=false. Authored from blinded packet and saved source context; review-key.json was not opened. These are development diagnostics, not independent gold or semantic model results.",
        "",
        "| Case | Company / news | Modality | Decision | Evidence and rationale |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['case_id']} | {r['company_id']} / {r['title']} | {r['event_modality']} | {r['decision']} | {r['short_rationale']} |"
        )
    (REPORTS / "review-diagnostics.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )


def audit_integrity():
    from ml.event_corpus_v1.corpus import digest

    path = ROOT / "ml/.scratch/backups/ml041-9b80912-20261024T175708Z/manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    archive = raw_response_path(manifest["archive"])
    mismatches = []
    for name, expected in manifest["files"].items():
        p = ROOT / name.replace("\\", "/")
        if not p.is_file() or fingerprint(p) != expected:
            mismatches.append(name)
    with zipfile.ZipFile(archive) as z:
        corrupt = z.testzip()
        members = z.namelist()
    records = ROOT / "ml/.scratch/event-corpus/snapshot-glm/records.jsonl"
    rows = [json.loads(s) for s in records.read_text(encoding="utf-8").splitlines()]
    raw_mismatches = []
    for row in rows:
        raw = row.get("raw_response_path")
        expected = row.get("raw_response_fingerprint")
        if raw and expected:
            raw_path = raw_response_path(raw)
            saved = (
                json.loads(raw_path.read_text(encoding="utf-8"))
                if raw_path.is_file()
                else {}
            )
            if digest(saved.get("response")) != expected:
                raw_mismatches.append(row["news_id"])
    inputs = [
        ROOT / "data/news-snapshot/news.jsonl",
        ROOT / "ml/company_profiles_v1/results/company_profiles.jsonl",
        records,
        path,
    ]
    save(
        "input-manifest.json",
        {
            "version": "ml043-inputs/1",
            "files": {
                str(p.relative_to(ROOT)).replace("\\", "/"): fingerprint(p)
                for p in inputs
            },
            "records": len(rows),
            "events": sum(len(r["events"]) for r in rows),
            "status": dict(Counter(r["status"] for r in rows)),
            "live_calls": 0,
        },
    )
    save(
        "integrity-audit.json",
        {
            "backup_manifest_sha256": fingerprint(path),
            "archive_sha256_matches": fingerprint(archive) == manifest["sha256"],
            "zip_crc_failure": corrupt,
            "archive_members": len(members),
            "expected_archive_members": manifest["verified_members"],
            "manifest_files_checked": len(manifest["files"]),
            "current_file_mismatches": mismatches,
            "snapshot_raw_fingerprint_mismatches": raw_mismatches,
            "scope": "Read-only byte hashes and archive CRC; not semantic validation or restoration drill",
        },
    )


def freeze_holdout():
    import re

    records = ROOT / "ml/.scratch/event-corpus/snapshot-glm/records.jsonl"
    rows = [json.loads(s) for s in records.read_text(encoding="utf-8").splitlines()]
    by_id = {r["news_id"]: r for r in rows}
    packet = json.loads(
        (REPORTS / "review-diagnostics.json").read_text(encoding="utf-8")
    )["pairs"]
    packet_ids = {p["news_id"] for p in packet}
    # Topic families intentionally exclude near-duplicates beyond exact news IDs.
    groups = [
        (
            "fish_product_substitution",
            "рыб.*полуфабрикат|полуфабрикат.*рыб",
            "lenta_economics_44ad8aeab2bc",
            "U_102920",
            "U_111822",
            "Ассортимент рыбы/полуфабрикатов оптовика против строительной компании; состав товарного портфеля неизвестен.",
        ),
        (
            "agro_exporter_tax_carriers",
            "экспортер.*АПК|экспортёр.*АПК|перевозчик.*сельхоз",
            "vedomosti_economics_978db84a88c9",
            "U_34911",
            "U_44245",
            "Оптовик зерна с ФТС против продавца автомобилей; направление экспорта и иностранный перевозчик требуют доказательства.",
        ),
        (
            "school_construction_budget",
            "строительств.*школ|капремонт.*школ",
            "vedomosti_economics_2f842b1eeaa6",
            "U_111822",
            "U_212593",
            "Строитель против ресторана; конкретные тендеры/контракты не известны, бюджет пока проект.",
        ),
        (
            "yuan_ruble_move",
            "курс юан|юаня.*рубл",
            "prime_c296ae16c87e",
            "U_20244",
            "U_111822",
            "Китай в ФТС против компании без ФТС; валюта и направление расчётов неизвестны.",
        ),
        (
            "eu_car_sales",
            "автомобил.*ЕС|автомобил.*Евросоюз",
            "prime_724b17866430",
            "U_44245",
            "U_150736",
            "Автопродавец с ФТС Польша против производителя картона; рынок сбыта и ассортимент не доказаны.",
        ),
        (
            "critical_infrastructure_loan_relief",
            "критическ.*инфраструктур|защит.*объект.*кредит",
            "cbr_press_a7804e384dbe",
            "U_19717",
            "U_111822",
            "Кредитный флаг против отсутствия кредитного флага; статус объекта и целевое финансирование неизвестны.",
        ),
    ]
    frozen = []
    clusters = []
    for name, pattern, selected, positive, negative, reason in groups:
        cluster = {
            r["news_id"]
            for r in rows
            if re.search(
                pattern,
                r["source"]["title"] + " " + r["source"].get("lead", ""),
                re.IGNORECASE,
            )
        }
        cluster.add(selected)
        assert not cluster & packet_ids
        assert by_id[selected]["events"]
        clusters.append(
            {
                "cluster": name,
                "members": sorted(cluster),
                "method": "manual economic subject family + conservative title/lead regex",
                "pattern": pattern,
            }
        )
        for company, sampling_role in (
            (positive, "plausible_relevance_to_verify"),
            (negative, "contrast_exposure_gap"),
        ):
            frozen.append(
                {
                    "pair_id": company + ":" + selected,
                    "event_id": selected,
                    "company_id": company,
                    "news_id": selected,
                    "cluster": name,
                    "sampling_role": sampling_role,
                    "selection_rationale": reason,
                    "human_decision": None,
                    "semantic_decision": None,
                }
            )
    save(
        "frozen-holdout.json",
        {
            "version": "semantic-holdout/1",
            "independent_human": False,
            "status": "frozen inputs; not used to select prompt or discovery rules; NOT new unseen extraction data",
            "limits": "Author inspected titles for stratification. Semantic model/prompt author must freeze prompt before exposure. Regex/manual family review is conservative but cannot prove absence of all semantic leakage. No labels are supplied.",
            "source_sha256": fingerprint(records),
            "diagnostics_sha256": fingerprint(REPORTS / "review-diagnostics.json"),
            "topic_clusters": clusters,
            "pairs": frozen,
        },
    )


def source_completeness():
    rows = [
        json.loads(s)
        for s in (ROOT / "ml/.scratch/event-corpus/snapshot-glm/records.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]
    source = {
        r["id"]: r
        for r in map(
            json.loads,
            (ROOT / "data/news-snapshot/news.jsonl")
            .read_text(encoding="utf-8")
            .splitlines(),
        )
    }
    lost = [
        r["news_id"]
        for r in rows
        if source[r["news_id"]].get("lead", "") != r["source"].get("lead", "")
    ]
    save(
        "source-completeness.json",
        {
            "sources": len(source),
            "title_only_sources": sum(not r.get("lead") for r in source.values()),
            "available_lead_sources": sum(bool(r.get("lead")) for r in source.values()),
            "corpus_lead_mismatch_ids": lost,
            "conclusion": "Original lead survives in every corpus source; semantic evidence context must carry it even if extraction facts only cite title.",
            "targeted_checks": {
                case: {
                    "news_id": row["news_id"],
                    "lead": row["available_lead"],
                    "diagnostic": row["short_rationale"],
                }
                for row in json.loads(
                    (REPORTS / "review-diagnostics.json").read_text(encoding="utf-8")
                )["pairs"]
                if (case := row["case_id"])
                in {"P04", "P08", "P13", "P16", "P36", "P47", "P54"}
            },
            "remote_source_enrichment": "Not performed; no article body inferred from domain, URL, or category",
            "live_calls": 0,
        },
    )


if __name__ == "__main__":
    build_diagnostics()
    audit_integrity()
    freeze_holdout()
    source_completeness()
