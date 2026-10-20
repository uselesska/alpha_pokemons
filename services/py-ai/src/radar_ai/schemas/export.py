"""Генерация JSON Schema контрактов из pydantic-моделей.

Запуск из services/py-ai:
    uv run python -m radar_ai.schemas.export          # перезаписать contracts/schemas/*.schema.json
    uv run python -m radar_ai.schemas.export --check  # только сверить (для CI), код 1 при расхождении
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from radar_ai.schemas.insight import SCHEMA_VERSION, Insight

# Схема описывает JSON, который сервис отдаёт (mode="serialization"), а не то, что он готов принять.
SCHEMAS: dict[str, type[BaseModel]] = {
    "insight.schema.json": Insight,
}


def contracts_dir() -> Path:
    """Папка contracts/schemas в корне репозитория (ищем вверх от этого файла)."""
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "contracts" / "schemas"
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("не нашёл contracts/schemas выше " + str(Path(__file__).resolve()))


def build(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema(mode="serialization")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$comment": f"Сгенерировано из radar_ai.schemas ({model.__name__}, версия {SCHEMA_VERSION}). Руками не править.",
        **schema,
    }


def render(model: type[BaseModel]) -> str:
    return json.dumps(build(model), ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="не писать файлы, только сверить")
    ap.add_argument("--out", type=Path, help="куда писать (по умолчанию contracts/schemas)")
    args = ap.parse_args(argv)

    out = args.out or contracts_dir()
    stale = []
    for name, model in SCHEMAS.items():
        path = out / name
        text = render(model)
        current = path.read_text(encoding="utf-8") if path.exists() else None
        if current == text:
            continue
        if args.check:
            stale.append(name)
        else:
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"записал {path}")
    if stale:
        print("схемы отстают от моделей: " + ", ".join(stale) + " — запустите python -m radar_ai.schemas.export")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
