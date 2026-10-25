"""Общее для агентов: схемы ответов модели и промпты из prompts/."""

from pathlib import Path
from typing import Any

from pydantic import BaseModel


class LLMOutput(BaseModel):
    """Ответ модели. В схеме для модели все поля обязательные: шлюз в режиме json_schema выдаёт только их —
    с необязательными Qwen вернул один {"outcome": ...}. Но режим нестрогий, и модель может поле пропустить,
    поэтому при разборе списки по умолчанию пустые — из-за пропущенного списка не переделываем весь ответ."""

    @classmethod
    def model_json_schema(cls, *args: Any, **kwargs: Any) -> dict[str, Any]:
        schema = super().model_json_schema(*args, **kwargs)
        for obj in [schema, *schema.get("$defs", {}).values()]:
            if "properties" in obj:
                obj["required"] = list(obj["properties"])
                for prop in obj["properties"].values():
                    prop.pop("default", None)
        return schema


def load_prompt(name: str) -> str:
    """Промпты лежат файлами (prompts/): в образе — /app/prompts, при разработке — рядом с пакетом."""
    for base in (Path.cwd() / "prompts", Path(__file__).resolve().parents[3] / "prompts"):
        path = base / f"{name}.md"
        if path.is_file():
            return path.read_text(encoding="utf-8")
    raise FileNotFoundError(f"промпт {name}.md не найден")
