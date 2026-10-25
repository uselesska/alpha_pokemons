# storage — Postgres

Репозитории для таблиц из `docs/data-model`. Схема задаётся миграциями из `../../migrations`.

| Файл | Таблицы | Кто пользуется |
|---|---|---|
| `companies.go` | `companies`, `payments`, `data_load_runs` | `GET /company/profile`, снимок профиля для проверки новости |
| `auth.go` | `users`, `auth_sessions` | вход, сессии |
| `analyses.go` | `admin_analyses` | очередь административных проверок |
| `news.go` | `ingest_sources`, `event_clusters`, `news`, `enrichment_jobs` | `cmd/ingest`: конвейер и состояние обхода |
| `insights.go` | `insights`, `agent_traces`, `agent_trace_steps` | `GET /feed`, `GET /insights/...` и `/trace` при `API_MOCKS=false` |
| `parser.go` | `news`, `event_clusters`, `news_input_versions`, legacy `enrichment_jobs` | прямой full-text parser PostgreSQL; одна транзакция и блокировка на время обхода |
| `recommendations.go` | `news_input_versions`, `company_profile_versions`, `recommendation_jobs`, `insight_candidates` | full-text snapshots, очередь расчётов компании/роли, lease/retry; Python consumer готов; ML-функция подключается отдельно |
| `audit.go` | `audit_events`; `agent_traces` (сумма токенов) | журнал аудита, дневной лимит токенов пользователя |

Интеграционные тесты (`*_postgres_test.go`) работают во временной схеме — `internal/testdb`, нужен `TEST_DATABASE_URL`.
