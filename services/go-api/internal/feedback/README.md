# feedback — оценки карточек «полезно / нет»

Обратная связь пользователей для мониторинга качества (критерий 8). Одна оценка на пользователя и карточку: повторная заменяет её, снять — `DELETE`.

| Запрос | Что делает | Ответ |
|---|---|---|
| `GET /insights/{id}/feedback` | своя оценка — какую кнопку подсветить | 200 `Feedback`; 404 `feedback_not_found` — ещё не оценивал |
| `PUT /insights/{id}/feedback` | поставить или заменить оценку | 200 `Feedback` |
| `DELETE /insights/{id}/feedback` | снять оценку, идемпотентно | 204 |

Тело `PUT`:

```json
{"rating": "not_useful", "reasons": ["obvious", "not_relevant"], "comment": "Это пересказ новости"}
```

| Поле | Значения |
|---|---|
| `rating` | `useful`, `not_useful` — обязательно |
| `reasons` | только при `not_useful`, без повторов: `not_relevant` «Не про нашу компанию», `inaccurate` «Ошибка в фактах или цифрах», `obvious` «Очевидно, пересказ новости», `no_action` «Непонятно, что делать», `other` «Другое» |
| `comment` | до 1000 символов; пробелы по краям обрезаются, пустая строка — `null` |

Оценить можно только карточку, которую пользователь видит: компания и роль — из сессии, чужая или скрытая карточка — 404 `insight_not_found`. Ошибки тела — 400 `invalid_request` с объяснением в `detail`, тело больше 8 КиБ — 413. Контракт — `contracts/openapi/public-api.yaml`.

## Хранение

Таблица `insight_feedback` (миграция `0008_feedback`). Вместе с оценкой сервер запоминает компанию, бизнес-роль, `trace_id` карточки и `data_source`: `agent` — карточка агента, `demo_fixture` — фикстура при `API_MOCKS=true`, в метрики не берётся. Через `trace_id` оценка связывается с прогоном агента: моделью, промптом, итерациями критика.

Комментарий — недоверенный текст для аналитиков: в журнал аудита (там только факт запроса) и в LLM не попадает. При `AUTH_DEMO_TOKENS=true` демо-пользователей нет в `users`, поэтому оценки хранятся в памяти процесса (`Memory`) до перезапуска.

## Метрики

Доля полезных карточек за неделю по ролям и главные причины «не полезно» — только карточки агента:

```sql
SELECT role,
       count(*) AS votes,
       round(avg((rating = 'useful')::int), 2) AS useful_share
FROM insight_feedback
WHERE data_source = 'agent' AND updated_at > now() - interval '7 days'
GROUP BY role;

SELECT reason, count(*)
FROM insight_feedback, unnest(reasons) AS reason
WHERE data_source = 'agent'
GROUP BY reason ORDER BY count(*) DESC;
```
