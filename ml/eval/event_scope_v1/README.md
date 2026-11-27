# event-discovery/4: офлайн-сравнение отбора

`compare.py slots` — без модели. Для каждого из 115 профилей выбирает два слота ленты так, как это делает `request_feed`, и считает, сколько слотов уходит на общеэкономические новости (ставка, МРОТ). Старые правила `background-common/1` воспроизведены в скрипте вместе с бонусами за заголовок.

```bash
python -m ml.eval.event_scope_v1.compare slots data/news-snapshot/news.jsonl
```

На `data/news-snapshot` (727 новостей, только заголовок и анонс), 26.11.2026:

| | Слотов | Из них макро | Компаний хотя бы с одной отраслевой новостью | Разных новостей |
|---|---:|---:|---:|---:|
| До (`background-common/1`) | 230 | 115 (50%) | 60 из 115 | 29 |
| После (текстовый предфильтр v4 + квота) | 199 | 39 (19,6%) | 84 из 115 | 35 |

До изменения первые места занимали «ЦБ Турции снизил ставку» (73 слота на две новости) и МРОТ. Это нижняя граница эффекта: текстовый предфильтр работает только для новостей, у которых ещё нет событий. Подготовленные новости идут через `event-discovery/4`.

`compare.py fanout` считает охват `event-discovery/4` по подготовленным событиям и их области действия:

```bash
python -m ml.eval.event_scope_v1.compare fanout events.jsonl scopes.jsonl
```

Выгрузка с сервера, только чтение:

```sql
-- events.jsonl: {"news_id": "<id новости>", "event": {...}}
COPY (SELECT json_build_object('news_id', n.payload->>'id', 'event', e)
      FROM ml_common_news c JOIN news_input_versions n ON n.id = c.news_id,
      jsonb_array_elements(c.artifact->'data') e
      WHERE c.version = 'background-common/1' AND c.status = 'ready') TO STDOUT;
-- scopes.jsonl: записи event_scope
COPY (SELECT s FROM ml_common_scopes c, jsonb_array_elements(c.artifact->'data') s
      WHERE c.status = 'ready') TO STDOUT;
```

Что ещё не измерено: точность области действия и решений Semantic на новых новостях. Для этого нужна слепая разметка людьми на срезе, которого не было при разработке, с отрицательными примерами. Метрики: доля немакро среди опубликованных карточек, precision по разметке, охват размеченных связей при фиксированном бюджете вызовов.
