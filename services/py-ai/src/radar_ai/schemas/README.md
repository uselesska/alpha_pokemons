# schemas — модели данных

pydantic-модели контрактов из `contracts/schemas`. Направление генерации — отсюда наружу: JSON Schema строится из моделей (`python -m radar_ai.schemas.export`), тест `tests/unit/test_insight_schema.py` ловит расхождение файла с моделями и проверяет фикстуры `contracts/fixtures`.

| Модуль | Контракт |
|---|---|
| `insight.py` | `insight.schema.json` — карточка инсайта: `Insight`, утверждения `Claim` / `Fact` / `BankView` / `Consequence` / `Action` с `kind` (`fact` / `alfa_view` / `ai_inference`), `source_ids`, `feature_refs` |

Модель валидирует больше, чем JSON Schema: что все `source_ids` и `feature_refs` разрешаются внутри карточки. Агенту это даёт бесплатную проверку для критика: `Insight.model_validate(draft)` падает на выдуманном источнике.

Дальше здесь появятся обогащённая новость, профиль компании, чанк аналитики, трасса, события SSE.
