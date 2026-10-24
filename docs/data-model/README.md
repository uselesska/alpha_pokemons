# data-model — модель данных

Описание таблиц Postgres и их связей; источник правды для структуры — миграции в `services/go-api/migrations`.

## Готово: данные о компаниях (`0002_company_data`)

Грузит `cmd/seed`; колонки повторяют поля CSV кейса в нижнем регистре. Внешних ключей между таблицами нет: 72% рёбер платежей и 63% связей физлиц ведут к компаниям, которых нет в таблице юрлиц.

| Таблица | Строк (данные организаторов) | Ключ и индексы | Что важно |
|---|---|---|---|
| `companies` | 85 513 | PK `synthetic_u`, индекс `group_id` | флаги — boolean; производные `okved_class` / `okved_subclass` / `okved_group`, `fts_countries text[]`; `revenue_company` — рубли |
| `company_person_links` | 12 514 | PK (`synthetic_f`, `synthetic_u`), индекс `synthetic_u` | сырые id физлиц в LLM не передаём |
| `payments` | 1 353 162 | PK (`payer`, `beneficiary`) — он же индекс по `payer`; индекс `beneficiary` | пара «плательщик → получатель» одна, повторы просуммированы (`source_rows`), платежей себе нет |
| `data_load_runs` | — | PK `id` | журнал загрузок: sha256 файлов, версия загрузчика, отчёт `stats` |
| `data_load_rejects` | — | индекс `run_id` | отбракованные строки (до 1000 на файл за запуск) |

Правила очистки — [services/go-api/cmd/seed/README.md](../../services/go-api/cmd/seed/README.md).

## Готово: пользователи и проверки новостей (`0003_auth`, `0004_analyses`)

Авторизация (`0003_auth`): `users` (логин, хеш пароля, права, компания и бизнес-роль) и `auth_sessions` (хеш токена, пользователь, срок действия). У администратора компания и бизнес-роль отсутствуют. Учётки не связаны FK со справочником `companies`: CSV-loader заменяет его через TRUNCATE, а демо-компании доступны из фикстур. Сессии связаны FK с пользователями и удаляются вместе с ними.

Административные предпросмотры (`0004_analyses`): `admin_analyses` — запрос, снимок профиля, кто запросил, компания и бизнес-роль, состояние очереди, lease, времена, результат/ошибка. Не публикуются в пользовательскую ленту. Автоматический повтор после аварии не выполняется.

## Готово: новости (`0005_news`)

Пишет `cmd/ingest` ([internal/ingest](../../services/go-api/internal/ingest/README.md)); py-ai читает новости и забирает задачи обогащения.

| Таблица | Ключ и индексы | Что важно |
|---|---|---|
| `ingest_sources` | PK `id` (id из `config/sources.yaml`) | издание (`publisher` → `Source.publisher` в карточке), тип `regulator` / `media`; состояние обхода: последний успешный и следующий обход, сбои подряд, ошибка, ETag; убранный из конфига источник — `enabled = false` |
| `event_clusters` | PK `id` (bigserial), индекс `last_published_at` | событие = перепечатки одного материала; `news_count`, `sources_count` — для `novelty` в скоре |
| `news` | PK `id`, `url` UNIQUE, индексы `cluster_id`, `published_at`, (`source_id`, `published_at`) | `id` = `<источник>_<12 hex sha256 канонической ссылки>` — одинаков на любой машине; в карточке — `news:<id>`. `body` — текст без разметки, `simhash` — отпечаток для дедупа, `is_duplicate` / `dedup_distance` — перепечатка и насколько близка, `date_guessed` — даты в ленте не было |
| `enrichment_jobs` | PK `news_id`, частичные индексы по `queued` и `running` | очередь для py-ai: только первая новость кластера, `priority` 10 у ЦБ; ставится в одной транзакции с новостью + `NOTIFY news_enrichment` (payload — id новости). Как брать задачу (`FOR UPDATE SKIP LOCKED`, lease, повторы) — комментарий в миграции |

## Готово: таблицы под py-ai (`0006_agent`)

Пишет py-ai, go-api читает `insights`. Эмбеддинги — `vector` без размерности, рядом `embedding_model`: модель ещё не выбрана, сравнивать можно векторы одной модели; размерность и HNSW-индекс зададим миграцией, когда модель зафиксируем.

| Таблица | Ключ и индексы | Что важно |
|---|---|---|
| `news_annotations` | PK `news_id`, GIN по `okved_classes`, `regions`, `countries`, `commodities`, `macro_factors` | разметка новости: `event_type` (как `Insight.event.event_type`), отрасли — классы ОКВЭД из 2 цифр как `companies.okved_class`, страны — как `companies.fts_countries`, `severity` 0–1, `facts`, `payload` целиком, модель и версия промпта, эмбеддинг |
| `research_documents` | PK `id` (id из `data/alfa-research/catalog.json`) | материалы ЦМИ Альфа-Банка: дата как в каталоге, `stale` → `Source.stale`, sha256 PDF |
| `research_chunks` | PK (`document_id`, `page`, `chunk_no`), индекс `source_ref`, GIN по `tsv` | фрагмент страницы (`text` / `table` / `chart`); `source_ref` = `alfa:<документ>#p<страница>` — готовый `source_id` для карточки; `tsv` — полнотекстовый поиск рядом с векторным |
| `agent_traces` | PK `id` (`tr_…`), индексы (`company_id`, `started_at`), `started_at` | трасса прогона агента (`feed` / `analysis` / `chat`): план, исход, токены и рубли для дневного бюджета, ошибка |
| `agent_trace_steps` | PK (`trace_id`, `seq`) | шаг: стадия (plan / tool / llm / draft / critic / revise / final), инструмент, усечённые вход и выход, `source_ids` и `feature_refs` шага, модель, токены, длительность — критерий 12 |
| `insights` | PK `id`, UNIQUE (`cluster_id`, `company_id`, `role`), индекс ленты (`company_id`, `role`, `impact_score` DESC, `event_published_at` DESC, `id`) | карточка «событие × компания × роль»: `card` — JSON по `insight.schema.json` целиком; `impact_*`, `event_published_at`, `created_at`, `trace_id` заполняет триггер из `card`; `trace_id` — FK на `agent_traces` (сначала трасса, потом карточка); `status = 'hidden'` снимает карточку с ленты. Пересчёт события — upsert по (`cluster_id`, `company_id`, `role`) |

## Готово: аудит и учёт токенов (`0007_audit`)

| Таблица | Ключ и индексы | Что важно |
|---|---|---|
| `audit_events` | PK `id`, индексы `at`, (`user_id`, `at`), `request_id`, `trace_id` | журнал: `source` go-api / py-ai, `kind` `http_request` / `ai_call` (go-api) и `tool_call` / `llm_call` (py-ai), действие, цель, итог `ok` / `error` / `denied`, длительность, модель и токены, `details` — код ошибки или усечённые аргументы. Тел запросов, паролей, текстов вопросов и id физлиц нет ([audit](../../services/go-api/internal/audit/README.md)) |
| `agent_traces` + `user_id`, `request_id` | индексы (`user_id`, `started_at`), `request_id` | прогон по запросу пользователя: сумма токенов за сутки по Москве — дневной лимит `USER_DAILY_TOKEN_LIMIT`; `plan` — JSON-массив строк (CHECK) |
| `agent_trace_steps` + `summary` | — | итог шага для человека: его видят `/insights/{id}/trace` и событие `step`; `input` / `output` наружу не отдаются |

Новая колонка или таблица для py-ai — запрос Бэкенду 1 и новая миграция: py-ai свои миграции не заводит.

## Полный текст и расчёты по ролям (`0009_recommendations`)

Добавлены `news_input_versions`, `company_profile_versions`, `recommendation_jobs`, `insight_candidates`. [Как запускать и пользоваться](fulltext-pipeline.md). Старый ML NewsSnapshot title+lead остаётся отдельным контрактом; Python worker очереди реализован; для реальных расчётов нужна ML-функция полного текста и роли.

## Готово: оценки карточек (`0008_feedback`)

| Таблица | Ключ и индексы | Что важно |
|---|---|---|
| `insight_feedback` | PK (`user_id`, `insight_id`), индексы `insight_id`, `updated_at` | оценка «полезно / нет» ([feedback](../../services/go-api/internal/feedback/README.md)): одна на пользователя и карточку, повторная заменяет; `reasons` — справочник причин, только у `not_useful`; `comment` до 1000 символов. `user_id` — FK на `users` с каскадом; `insight_id` без FK, потому что при `API_MOCKS=true` оценивают фикстуры. Срез на момент оценки: `company_id`, `role`, `trace_id`, `data_source` (`agent` / `demo_fixture`) |

## Дальше

Планируемые группы таблиц:

| Группа | Таблицы (черновик) | Откуда данные |
|---|---|---|
| Компании | компании, группы компаний, связи с физлицами (только агрегаты), платежи между компаниями | CSV организаторов / синтетика |
| Профили | профиль чувствительности компании, топ контрагентов с долей платежей | py-ai/profiles |
| Пользователи (готово) | users, auth_sessions | явный `cmd/seed -demo-users` |
| Аналитика банка | тезисы позиции банка (документы и чанки — готово) | py-ai/research, ML |
| Инсайты (готово) | карточки, оценки пользователей «полезно / нет» | py-ai, web → go-api |
| Аудит | журнал запросов, вызовов инструментов и LLM, квоты пользователей (трассы — готово) | go-api/audit, go-api/quota |

Сюда же — ER-диаграмма (`er.md` или картинка).
