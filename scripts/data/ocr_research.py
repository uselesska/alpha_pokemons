#!/usr/bin/env python3
"""OCR аналитики Альфа-Банка: все 9 PDF — сканы без текстового слоя.

Каждую страницу рендерим в PNG (pdftoppm) и распознаём tesseract (rus+eng).
Результат: data/alfa-research/text/<имя_pdf>.md, страницы разделены маркером
`<!-- page N -->` — по нему пайплайн research режет чанки и ставит ссылку на страницу.

Нужно: poppler-utils (pdftoppm) и tesseract с языком rus
  Ubuntu/Debian:  apt install poppler-utils tesseract-ocr tesseract-ocr-rus
  Windows:        choco install poppler tesseract  (+ rus.traineddata в tessdata)

Запуск из корня репозитория:
    python scripts/data/ocr_research.py                 # все PDF
    python scripts/data/ocr_research.py ALFA-7M26.pdf   # один файл
    python scripts/data/ocr_research.py --force         # перезаписать готовые

Таблицы и графики tesseract читает плохо. Для них в py-ai стоит прогонять страницы
через мультимодальную модель (Qwen3-VL-30B-A3B-Instruct из списка кейса) и сохранять
рядом как <имя_pdf>.vl.md — этот скрипт даёт быстрый текстовый слой для поиска.
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data" / "alfa-research"
OUT = SRC / "text"


def need(tool: str) -> None:
    if shutil.which(tool) is None:
        sys.exit(f"не найден {tool} — см. установку в шапке скрипта")


def has_rus() -> bool:
    out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True).stdout
    return "rus" in out.split()


def ocr_pdf(pdf: Path, dpi: int, lang: str) -> str:
    parts = []
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-png", str(pdf), f"{tmp}/p"], check=True)
        pages = sorted(Path(tmp).glob("p-*.png"), key=lambda p: int(p.stem.split("-")[-1]))
        for i, png in enumerate(pages, 1):
            text = subprocess.run(["tesseract", str(png), "-", "-l", lang, "--psm", "3"],
                                  capture_output=True, text=True, check=True).stdout
            parts.append(f"<!-- page {i} -->\n{text.strip()}\n")
            print(f"  {pdf.name}: страница {i}/{len(pages)}")
    return f"<!-- source: {pdf.name} -->\n\n" + "\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", nargs="*", help="имена PDF в data/alfa-research (по умолчанию все)")
    ap.add_argument("--dpi", type=int, default=250)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    need("pdftoppm")
    need("tesseract")
    if not has_rus():
        sys.exit("у tesseract нет языка rus — установите tesseract-ocr-rus или rus.traineddata")

    OUT.mkdir(exist_ok=True)
    pdfs = [SRC / f for f in args.files] if args.files else sorted(SRC.glob("*.pdf"))
    for pdf in pdfs:
        target = OUT / f"{pdf.stem}.md"
        if target.exists() and not args.force:
            print(f"пропуск {pdf.name}: уже есть {target.relative_to(ROOT)}")
            continue
        target.write_text(ocr_pdf(pdf, args.dpi, "rus+eng"), encoding="utf-8")
        print(f"готово  {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
