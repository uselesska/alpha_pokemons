# schemas — JSON Schema общих объектов

Планируемые схемы:

| Файл | Объект |
|---|---|
| `insight.schema.json` | Карточка инсайта: событие и факты, релевантность и совпавшие признаки, почему важно, риски, возможности, действия, позиция банка, уверенность, `trace_id` |
| `claim.schema.json` | Одно утверждение внутри инсайта: `text`, `kind` (`fact` / `alfa_view` / `ai_inference`), `source_ids`, `feature_refs` |
| `news-enriched.schema.json` | Новость после обогащения: источник, дата, тип события, отрасли (ОКВЭД), регионы, страны, товары, макрофакторы, факты |
| `company-profile.schema.json` | Профиль чувствительности компании: отрасль, масштаб, продукты банка, ВЭД-страны, регион, топ контрагентов с ОКВЭД и долей платежей, группа |
| `research-chunk.schema.json` | Фрагмент аналитики Альфа-Банка с метаданными и структурированным тезисом позиции банка |
| `trace.schema.json` | Трасса агента: план, вызовы инструментов с аргументами и результатами, замечания критика, итерации доработки |
| `agent-event.schema.json` | Событие SSE-потока, которое видит фронт: шаг начат / завершён, вызов инструмента, замечание критика, финальный ответ, ошибка |

Черновик инсайта из плана работы:

```json
{
  "event": {"title": "...", "facts": [{"text": "...", "kind": "fact", "source_ids": ["news:812"]}]},
  "relevance": {"score": 0.82, "matched_features": ["CL_PRODUCT_LOA_MARK", "counterparty_okved:24"]},
  "why_it_matters": [{"text": "...", "kind": "ai_inference", "feature_refs": ["CL_PRODUCT_LOA_MARK"], "source_ids": ["news:812"]}],
  "risks": [], "opportunities": [], "actions": [],
  "bank_view": [{"text": "...", "kind": "alfa_view", "source_ids": ["alfa:key_rate_sep26#p3"]}],
  "confidence": "medium",
  "trace_id": "tr_..."
}
```

Формат идентификаторов источников: `news:<id>`, `alfa:<doc_slug>#p<номер фрагмента>`, `profile:<поле>`, `graph:<связь>`.
