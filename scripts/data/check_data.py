#!/usr/bin/env python3
"""Проверка данных организаторов: файлы на месте, контрольные суммы и схема совпадают.

Запуск из корня репозитория:
    python scripts/data/check_data.py            # проверить по data/manifest.json
    python scripts/data/check_data.py --rebuild  # пересобрать манифест (после замены файлов)

Только стандартная библиотека — работает без venv.
"""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "manifest.json"

CSV_SCHEMA = {
    "data/raw/df_Uid_data_hack.csv": [
        "SYNTHETIC_U", "ORG_TYPE", "OKFS_NAME", "COMPANY_AGE_YEARS_GRADATION", "ECO_MARK_LABEL",
        "MAINOKVED_CODE", "MAINOKVED_NAME", "NEGATIVEMARK", "AMOUNT_WORKERS_FNS_GRADATION",
        "AMOUNT_WORKERS_SPARK_GRADATION", "CL_TYPE", "CL_PRODUCT_RKO_MARK", "CL_PRODUCT_GAR_MARK",
        "CL_PRODUCT_LOA_MARK", "CL_PRODUCT_LEA_MARK", "CL_PRODUCT_DEP_MARK", "CL_PRODUCT_ZPP_MARK",
        "FTS_FLAG", "FTS_COUNTRY_NAME", "FACTORING_MARK", "REVENUE_COMPANY", "GROUP_ID", "CITY", "REGION",
    ],
    "data/raw/df_Fid_Uid_link_hack.csv": ["SYNTHETIC_F", "CITY_NAME", "RC_NAME", "SYNTHETIC_U"],
    "data/raw/df_Uid_payment_hack.csv": ["BENEFICIARY", "PAYER", "PAY_AMT", "PAY_CNT"],
}
PDF_DIR = "data/alfa-research"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def csv_info(path: Path):
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        header = next(reader)
        rows = sum(1 for _ in reader)
    return header, rows


def pdf_pages(path: Path):
    try:
        out = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, check=True).stdout
        for line in out.splitlines():
            if line.startswith("Pages:"):
                return int(line.split()[1])
    except (OSError, subprocess.CalledProcessError):
        return None
    return None


def collect():
    files = {}
    for rel, columns in CSV_SCHEMA.items():
        p = ROOT / rel
        if not p.exists():
            continue
        header, rows = csv_info(p)
        files[rel] = {"kind": "csv", "bytes": p.stat().st_size, "sha256": sha256(p),
                      "rows": rows, "columns": header, "schema_ok": header == columns}
    for p in sorted((ROOT / PDF_DIR).glob("*.pdf")):
        rel = p.relative_to(ROOT).as_posix()
        files[rel] = {"kind": "pdf", "bytes": p.stat().st_size, "sha256": sha256(p), "pages": pdf_pages(p)}
    return files


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true", help="пересобрать data/manifest.json")
    args = ap.parse_args()

    if args.rebuild:
        files = collect()
        bad = [k for k, v in files.items() if v.get("schema_ok") is False]
        MANIFEST.write_text(json.dumps({"files": files}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"manifest: {len(files)} файлов записано в {MANIFEST.relative_to(ROOT)}")
        for k in bad:
            print(f"  ! схема не совпадает: {k}")
        return 1 if bad else 0

    expected = json.loads(MANIFEST.read_text(encoding="utf-8"))["files"]
    problems = 0
    for rel, meta in expected.items():
        p = ROOT / rel
        if not p.exists():
            print(f"НЕТ    {rel}  — положите файл (см. data/raw/README.md)")
            problems += 1
            continue
        if sha256(p) != meta["sha256"]:
            print(f"ИНОЙ   {rel}  — контрольная сумма не совпадает с манифестом")
            problems += 1
            continue
        if meta["kind"] == "csv":
            header, _ = csv_info(p)
            if header != CSV_SCHEMA[rel]:
                print(f"СХЕМА  {rel}  — заголовок не совпадает с ожидаемым")
                problems += 1
                continue
        print(f"OK     {rel}")
    print("всё на месте" if not problems else f"проблем: {problems}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
