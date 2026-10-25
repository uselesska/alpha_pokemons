# schemas — JSON Schema общих объектов

| Файл | Объект | Статус |
|---|---|---|
| `insight-candidate-v2.schema.json` | Минимальная граница хранения кандидата полного текста с ролью и цитатами body | v2 для нового worker; полную ML-семантику проверяет producer, это не Insight |
| `news-fulltext.schema.json` | Заголовок и полный текст с источником, датой и качеством извлечения | новый контракт v1; Python extractor ещё не подключён |
| `recommendation-input.schema.json` | Полная новость + точный профиль компании + роль + версии | новый worker-контракт v1, модели Go/Python; ML-функция полного текста/роли ещё нужна |
| `insight.schema.json` | Карточка инсайта и утверждения внутри неё (`$defs/Claim`) | готово, v1.0 |
| `news-enriched.schema.json` | Новость после обогащения: источник, дата, тип события, отрасли (ОКВЭД), регионы, страны, товары, макрофакторы, факты | план |
| `company-profile.schema.json` | Профиль чувствительности компании: отрасль, масштаб, продукты банка, ВЭД-страны, регион, топ контрагентов с ОКВЭД и долей платежей, группа | план |
| `research-chunk.schema.json` | Фрагмент аналитики Альфа-Банка с метаданными и структурированным тезисом позиции банка | план |
| `trace.schema.json` | Трасса агента: план, вызовы инструментов с аргументами и результатами, замечания критика, итерации доработки | хранение — таблицы `agent_traces`, `agent_trace_steps` (миграции 0006, 0007); то, что видит фронт, — `InsightTrace` в `contracts/openapi` |
| `agent-event.schema.json` | Событие SSE-потока `/insights/{id}/ask` и `/agent/chat`: `run_started`, `step` (seq: running → итог), `answer` (утверждения как в карточке), `error`, `done` (trace_id, расход токенов) | черновик 0.1, написан руками (Бэкенд 1); когда в py-ai появятся pydantic-модели — генерируется из них |

## insight.schema.json

**Генерируется, руками не правим.** Источник правды — pydantic-модели [`services/py-ai/src/radar_ai/schemas/insight.py`](../../services/py-ai/src/radar_ai/schemas/insight.py). Поменяли модель → в `services/py-ai`:

```bash
uv run python -m radar_ai.schemas.export
```

Тест `tests/unit/test_insight_schema.py` падает, если файл отстал от моделей. Примеры карточек — в [`../fixtures`](../fixtures/README.md).

Карточка отвечает на 6 вопросов кейса:

| Вопрос | Поле |
|---|---|
| Что произошло? | `event` — заголовок, тип, дата и `facts` (только `kind: fact`) |
| Почему это важно для этой компании? | `relevance` (скор и `matched_features` — «Почему вы это видите»), `why_it_matters` |
| Какие последствия возможны? | `risks`, `opportunities` — с `level` и `horizon` |
| Какие действия могут быть релевантны? | `actions` — `action_type`: действие, вопрос для анализа или сценарий; `bank_product` для нативной кнопки |
| Как это оценивает банк? | `bank_view` (только `kind: alfa_view`); пусто — причина в `data_gaps` |
| На чём основан вывод? | `sources`, `source_ids` и `feature_refs` в каждом утверждении, `trace_id` |

Плюс бейдж `impact` (направление, сила, `score` для сортировки ленты), `headline` — заголовок-вывод, `confidence`, `data_gaps`.

Правила, которые проверяет валидация:

- `kind`: `fact` — хотя бы один `source_id`; `alfa_view` — хотя бы один источник `alfa:...`. Эти два правила есть и в JSON Schema (`allOf`/`if`), их видят валидаторы Go и фронта.
- Только в pydantic (JSON Schema такое не выражает): каждый `source_id` есть в `sources`, каждый `feature_ref` — в `relevance.matched_features`, тип источника совпадает с префиксом id, id не повторяются.
- Лишние поля запрещены, поля со значениями по умолчанию в ответе есть всегда (пустой список, `null`).

Форматы идентификаторов:

| Что | Формат | Пример |
|---|---|---|
| Новость | `news:<id>` | `news:cbr_rate_20260911` |
| Материал банка | `alfa:<id из catalog.json>#p<страница>` | `alfa:key_rate_0911#p1` |
| Поле профиля | `profile:<поле>` | `profile:CL_PRODUCT_LOA_MARK` |
| Связь в графе платежей | `graph:<связь>` | `graph:buyers_okved:41` |
| Признак компании | `<поле>` или `<поле>:<значение>` | `CL_PRODUCT_LOA_MARK`, `counterparty_okved:41`, `FTS_COUNTRY_NAME:КИТАЙ` |
| Карточка / трасса / компания | `ins_…` / `tr_…` / `U_<число>` | `ins_u9000001_key_rate` |

Несовместимое изменение — новая версия: `schema_version` и `$comment` в файле.
