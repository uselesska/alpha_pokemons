# audit — журнал обращений

Таблица `audit_events` (миграция `0007_audit`): кто, что, когда и чем закончилось. go-api пишет два вида событий, py-ai — ещё два, в ту же таблицу:

| kind | Кто пишет | Что |
|---|---|---|
| `http_request` | go-api, `httpapi/observe.go` | каждый запрос к API, кроме `/health` и CORS-preflight: шаблон маршрута (`GET /insights/{insight_id}`), id из пути, пользователь, компания, права, HTTP-код, длительность, код ошибки (`details.code`) |
| `ai_call` | go-api, `chat` и `analyses` | вызов py-ai (`POST /agent/chat`, `POST /agent/insight`): итог, длительность, `trace_id`, токены и рубли из события `done`, исход или код ошибки |
| `tool_call`, `llm_call` | py-ai | вызов инструмента агента и LLM: имя, модель, токены, усечённые аргументы |

`status`: `ok`, `error`, `denied` (401, 403, 429 — отказ по правам или лимиту). Всё связывает `request_id` — заголовок `X-Request-Id`, который go-api выдаёт каждому ответу и передаёт в py-ai; py-ai пишет его же в `agent_traces.request_id` и в свои записи аудита (критерий 12).

В журнал не пишутся тела запросов, пароли, токены сессий, тексты вопросов (только их длина) и сырые id физлиц.

Запись асинхронная (`audit.Start`): `Record` кладёт событие в буфер на 1024 события и сразу возвращается, фоновый писатель сбрасывает пачки до 100 событий раз в секунду. Ответ пользователю не ждёт БД, сбой БД не роняет запрос; при переполнении или ошибке записи события считаются в `Dropped()` и в логе. При остановке API (SIGTERM) буфер дописывается.

```sql
-- что делал пользователь за сегодня
SELECT at, kind, action, target, status, http_status, details FROM audit_events
WHERE user_id = 'usr_demo_cfo_1' AND at >= current_date ORDER BY at;
-- вся цепочка одного вопроса: запрос, вызов агента, его инструменты и LLM
SELECT at, source, kind, action, status, prompt_tokens, completion_tokens FROM audit_events
WHERE request_id = 'req_…' ORDER BY at;
```
