# Радар влияния — новостная аналитика для крупного бизнеса

CSV-парсер новостей без PostgreSQL: из `services/go-api` выполнить `go run ./cmd/parser -period day` или `-period week`. Полные тексты сохраняются в `data/news/news.csv`, совместимый с текущим ML вход — в отдельный `news.ml.jsonl`. Повторные публикации не добавляются заново. [Запуск, поля CSV и ограничения истории RSS](services/go-api/cmd/parser/README.md).

[![CI](https://github.com/uselesska/alpha_pokemons/actions/workflows/ci.yml/badge.svg)](https://github.com/uselesska/alpha_pokemons/actions/workflows/ci.yml)

Хакатон «Альфа Будущее», кейс Альфа-Банка. Сервис для ЛПР крупных компаний (выручка > 15 млрд ₽): отбирает события, значимые для конкретной компании и роли пользователя, и объясняет их влияние с учётом аналитики Альфа-Банка. Это не новостная лента и не пересказ: каждая карточка отвечает на 6 вопросов кейса, а каждое утверждение помечено как факт, позиция банка или вывод AI и ведёт к источнику.

> **Статус интеграционной ветки (26.10.2026).** Работают React-кабинет, вход для 115 исходных профилей и пяти ролей, персональные карточки из PostgreSQL, проверяемая трасса и вопросы по карточке. Регулярный сборщик сохраняет новости; отдельная фоновая очередь готовит события и проверяет перспективные связи с компаниями, переиспользуя результаты между ролями. Готовые карточки выдаются сразу; отсутствующий ролевой анализ запускается по запросу. Локальная публикация выполняется по делегированию пользователя с Gate/Critic и проверкой происхождения. Индекс релевантности пока экспериментальный. [Текущий путь и лимиты](ml/mvp_integration/USER_FLOW.md), [фоновая обработка](ml/mvp_integration/BACKGROUND.md). Чистый Compose требует отдельной подготовки ML-артефактов и профилей; локальное демо не означает готовый production deploy.
>
> **Статус.** Готовы контракт карточки инсайта ([contracts/schemas](contracts/schemas/README.md)) и публичного API ([contracts/openapi](contracts/openapi/README.md)), загрузка CSV кейса в Postgres (`cmd/seed`), моки `/feed` и `/insights` из фикстур для фронта ([contracts/fixtures](contracts/fixtures/README.md)), вход/выход и `/me` с сессиями Postgres, фактический профиль компании `/company/profile` (Postgres и демо-фикстуры), административная проверка новости (Go-часть), сбор новостей по расписанию из 9 лент (ЦБ и деловые СМИ) с дедупом в кластеры событий и очередью обогащения для py-ai ([internal/ingest](services/go-api/internal/ingest/README.md)), таблицы под агента (разметка, чанки аналитики с pgvector, трассы, карточки), `/feed` и `/insights` из Postgres при `API_MOCKS=false`, трасса карточки «Как получен вывод» (`/insights/{id}/trace`), вопрос по карточке с потоком шагов агента по SSE (`/insights/{id}/ask`), журнал аудита и дневной лимит токенов на пользователя, выбор компании администратором (`/admin/companies`), синтетический набор данных для чистого `git clone` и резервный снапшот новостей, CI на каждый PR, фронт Альфа-Бизнеса на этом API ([services/web](services/web/README.md)): лента, карточка с чатом и трассой, профиль компании, оценка карточек, проверка новости администратором. Агента ещё нет: в `API_MOCKS=true` трасса и ответы чата — демо из карточек-фикстур, проверка новости завершается ошибкой «не подключён». README дополняем по ходу работы — к сдаче он должен закрывать все пункты формата сдачи кейса.

- Условия кейса: [docs/case/case.md](docs/case/case.md)
- План работы команды: [Claude Docs](https://claude.ai/artifact/QxW1dCoTDi33aWbUSVMHLz)

## Архитектура

Go отвечает за всё, что смотрит наружу и в сеть (API, ингест, аудит), Python — за всё, что думает (обогащение, профили, ранжирование, агент). Общая БД — Postgres с pgvector, чтобы не поднимать отдельную векторную базу на слабом сервере.

```
 Веб-клиент (макет Альфа-Бизнеса)
        │ REST + SSE
        ▼
 Go · API/BFF ── авторизация, роли, SSE, аудит, лимиты ──► Python · Агент
        │                                                    │ план → инструменты → черновик → критик → ответ
 Go · Ингест (RSS, ЦБ, дедуп)      Python · Обогащение      │
        │                          (разметка, эмбеддинги,   ├──► LLM API (модель на задачу из env)
        ▼                           профили, граф платежей)  │
 Postgres + pgvector ◄──────────────────────────────────────┘
 новости, чанки аналитики банка, профили, инсайты, трассы, аудит
```

Подготовка новостей и общих решений идёт в фоне; карточки для ролей сохраняются в БД. Вопросы по карточке используют проверенные утверждения и источники, без новой свободной генерации. Подробнее: [docs/architecture](docs/architecture/README.md).

## Структура репозитория

```
.
├── README.md                ← точка входа для жюри (этот файл)
├── THIRD_PARTY_NOTICES.md   ← сторонние библиотеки, модели, источники, датасеты, смоделированные интеграции
├── .env.example             ← все переменные окружения с комментариями
├── docker-compose.yml       ← единый запуск: postgres (pgvector), migrate, seed, ingest, go-api, py-ai, web
├── contracts/               ← источник правды для стыков между сервисами
│   ├── openapi/             ← публичный REST API: web ↔ go-api
│   ├── internal-api/        ← внутренний API: go-api ↔ py-ai
│   ├── schemas/             ← JSON Schema: инсайт, новость, профиль, трасса, события SSE
│   └── fixtures/            ← примеры карточек по схеме: на них работают моки go-api и фронта
├── services/
│   ├── go-api/              ← Go: API/BFF, ингест новостей, авторизация, аудит, загрузка CSV, миграции
│   ├── py-ai/               ← Python: LLM-клиент, обогащение, аналитика банка, профили, ранжирование, агент
│   └── web/                 ← фронтенд: макет Альфа-Бизнеса и все экраны сервиса
├── ml/                      ← EDA, карта «фактор → признаки», eval-набор и метрики качества
├── data/                    ← исходные CSV, аналитика банка, синтетика, резервный снапшот новостей
├── deploy/                  ← деплой на внешний сервер, reverse proxy
├── scripts/                 ← вспомогательные скрипты разработки и проверки
├── docs/                    ← кейс, архитектура, модель данных, продукт, качество, безопасность, защита
└── .github/                 ← шаблон PR, CI (workflows/ci.yml)
```

В каждой папке лежит `README.md`: что в ней будет, кто владелец и какие критерии кейса она закрывает.

## Зоны ответственности

| Роль | Владеет | Папки |
|---|---|---|
| Бэкенд 1, Go (Тима) | API/BFF, ингест, хранилище, инфраструктура | `services/go-api`, `deploy`, `docker-compose.yml`, `contracts/openapi` |
| Бэкенд 2, Python | AI-сервис и оркестратор агента | `services/py-ai`, `contracts/internal-api` |
| ML-инженер | Профиль, ранжирование, промпты, оценка | `ml`, `services/py-ai/src/radar_ai/profiles`, `.../ranking`, `services/py-ai/prompts` |
| Фронтенд | Макет Альфа-Бизнеса и экраны сервиса | `services/web` |
| Продакт | Сценарий, тексты, eval-разметка, защита | `docs/product`, `docs/quality`, `docs/scaling`, `docs/presentation`, `ml/eval/dataset` |

`contracts/schemas` — общая зона: меняем только через PR с аппрувом владельцев обеих сторон стыка.

## Требования к окружению

Для запуска нужен только Docker: Go, Python и Postgres живут в образах.

| Что | Версия | Зачем |
|---|---|---|
| Docker Engine | 24+ | все сервисы — в образах |
| Docker Compose | v2.24+ | `env_file` с `required: false` в `docker-compose.yml` |
| Свободные порты на хосте | 5432, 8080, 5173 | Postgres, API, веб; меняются через `POSTGRES_PORT`, `API_PORT`, `WEB_PORT` |
| Ключ OpenAI-совместимого LLM API | модели из Приложения 3 кейса | нужен агенту; без ключа работают вход, профиль компании и демо-лента |
| Исходящий HTTP(S) | — | загрузка новости по ссылке и сбор лент |

Для разработки без Docker: Go 1.25.7, Python 3.13 и uv 0.8.22, golangci-lint v2.11.4, Postgres 17 с pgvector (проще всего — сервис `postgres` из compose).

## Запуск

```bash
cp .env.example .env          # вписать LLM_BASE_URL / LLM_API_KEY; без .env работают значения по умолчанию
docker compose up -d --build --wait
# Для входа в демо: задайте DEMO_AUTH_PASSWORD в .env (минимум 12 байт), затем:
docker compose run --rm seed -demo-users
```

| Сервис | Что делает | Адрес с хоста |
|---|---|---|
| `postgres` | Postgres 17 + pgvector 0.8.1, данные в volume `pgdata` | `127.0.0.1:5432` |
| `migrate` | Разово применяет `services/go-api/migrations` и завершается | — |
| `seed` | Разово грузит CSV из `data/raw` (или `data/synthetic`) и завершается; те же файлы второй раз не грузит, без данных — пропускает | — |
| `ingest` | Сбор новостей по расписанию (`cmd/ingest`): ленты из `services/go-api/config/sources.yaml` → `news`, `event_clusters`, очередь `enrichment_jobs` | — (нужен исходящий HTTPS) |
| `py-ai` | AI-сервис (FastAPI) | только внутри сети `radar-net` |
| `go-api` | API/BFF; при `API_MOCKS=true` `/feed` и `/insights` отдают фикстуры, при `false` — карточки агента из Postgres | http://localhost:8080/health, http://localhost:8080/feed |
| `web` | Фронтенд: собранная статика на nginx, `/api/` проксируется на go-api (тот же origin, CORS не нужен) | http://localhost:5173 |

У каждого сервиса есть healthcheck; `go-api` и `py-ai` отвечают 200 на `/health`, только если доступна БД. Сбросить БД: `docker compose down -v`.

Зафиксированные версии:

| Что | Где зафиксировано |
|---|---|
| Go 1.25.7 | `services/go-api/Dockerfile`, `go.mod`; зависимости — `go.sum` |
| Python 3.13.7, uv 0.8.22 | `services/py-ai/Dockerfile`, `pyproject.toml`, `.python-version`; зависимости — `uv.lock` |
| Postgres, pgvector, nginx, migrate | теги образов в `docker-compose.yml` |

Данные организаторов в git не лежат. Без них `seed` загружает синтетику из [`data/synthetic`](data/synthetic/README.md): демо-компании `U_9000001`…`U_9000003` с теми же профилями, что в фикстурах, их контрагенты и 400 фоновых компаний. С данными организаторов: положите три CSV в `data/raw` (см. [data/raw/README.md](data/raw/README.md)) — `seed` загрузит их при следующем `docker compose up`. Как обрабатываются кривые значения — [cmd/seed](services/go-api/cmd/seed/README.md).

Вход: `POST /auth/login` с JSON `login` и `password`; логины `demo_cfo_1`, `demo_owner_1`, `demo_treasurer_1`, `demo_cfo_2`, `demo_cfo_3`, `demo_admin`. Пароль — заданный вами `DEMO_AUTH_PASSWORD`. Полученный `access_token` передавать в `Authorization: Bearer <access_token>` для `GET /me`, `/feed`, `/insights/...` и `POST /auth/logout`. Подробнее: [авторизация](services/go-api/internal/auth/README.md).

`API_MOCKS=true` включает только фикстуры данных. Вход обязателен; старые демо-токены и запросы без токена доступны только при явном `AUTH_DEMO_TOKENS=true` (для вёрстки, login/logout в этом режиме отключены).

`GET /company/profile` с тем же Bearer-токеном возвращает отрасль, масштаб, регион, продукты банка, ФТС, группу и агрегаты отраслей контрагентов. При `API_MOCKS=true` это явно помеченные демо-профили; при `false` — данные загруженной компании из Postgres (404, если компания пользователя отсутствует в справочнике). Подробности и значения `null` — [профиль компании](services/go-api/internal/companies/README.md).

Для `demo_admin`: `POST /admin/analyses` с `company_id`, `role` и `link` либо `title`+`text` создаёт проверку (202 и Location). `GET /admin/analyses/{analysis_id}` возвращает состояние и результат. В интеграционном демо Python реализует `/agent/insight` через ту же очередь и ML worker; результатом может быть карточка, отказ из-за недостатка данных или отдельная техническая/бюджетная ошибка. Для этого необходим запущенный worker и подготовленные приватные ML-артефакты; [контракт](contracts/internal-api/ai-api.yaml). Подробнее: [административный анализ](services/go-api/internal/analyses/README.md).

Если при старте в БД нет ни одной новости (новый сервер, источники заблокированы), `ingest` загружает резервный снапшот [`data/news-snapshot`](data/news-snapshot/README.md) и дальше обходит ленты как обычно.

На внешнем сервере к тому же compose добавляются [`deploy/docker-compose.prod.yml`](deploy/docker-compose.prod.yml) и reverse proxy Caddy: наружу открыты только 80/443, API доступен по `/api/*` (например, `https://<домен>/api/health`), моки и демо-токены выключены. Первый запуск, выкатка, откат и логи — [deploy/deploy.md](deploy/deploy.md).

> React-фронтенд собирается из `services/web/Dockerfile`. Подготовка приватных ML-артефактов для чистого сервера и внешнее развёртывание остаются отдельной задачей.

## Тесты, линтеры и CI

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) запускается на каждый PR и на push в `main`:

| Job | Что проверяет |
|---|---|
| `go-api` | `go mod tidy -diff` и `go mod verify`, golangci-lint v2.11.4 ([конфиг](services/go-api/.golangci.yml)), `go test -race ./...` с Postgres 17 + pgvector — интеграционные тесты идут на настоящей БД |
| `py-ai` | `uv sync --locked`, `ruff check`, `ruff format --check`, JSON Schema совпадает с pydantic-моделями, `pytest` |
| `web` | `npm ci` по `package-lock.json`, oxlint, `vite build` |
| `docker · go-api`, `docker · py-ai`, `docker · web` | `docker compose config`, сборка образов (без публикации) |
| `deploy` | prod-переопределения сливаются с `docker-compose.yml`, `Caddyfile` валиден с доменом и без |

Локально — те же команды:

```bash
cd services/go-api
golangci-lint run ./...
go test ./...
# + интеграционные тесты (загрузка CSV, сессии, профиль, очередь анализов) на Postgres из docker compose;
# каждый тест работает во временной схеме и public не трогает
TEST_DATABASE_URL="postgres://radar:change-me@localhost:5432/radar?sslmode=disable" go test ./...
```

```bash
cd services/py-ai
uv sync --locked
uv run ruff check . && uv run ruff format --check .
uv run pytest
```

```bash
cd services/web
npm ci
npm run lint && npm run build
```

| Что покрыто тестами | Где |
|---|---|
| Разбор RSS/Atom на сохранённых лентах (windows-1251, Atom, RDF, пресс-релизы ЦБ), нормализация, дедуп | `services/go-api/internal/ingest`, ленты — `sources/testdata` |
| Список источников (`config/sources.yaml` грузится), условный GET и классификация ошибок, расписание, повторы с бэкоффом, отсрочка падающего источника, предел параллелизма | `services/go-api/internal/ingest/sources`, `.../ingest/scheduler` |
| Конвейер ингеста на Postgres: кластеры перепечаток после перезапуска, очередь обогащения и `NOTIFY`, состояние обхода; миграции откатываются и накатываются | `services/go-api/internal/storage` |
| Трасса `/insights/{id}/trace` по OpenAPI (моки и Postgres); поток `/insights/{id}/ask`: каждое событие по `agent-event.schema.json`, порядок, ошибки агента → `error` + `done`, зависание, ссылки в никуда, лимит и один вопрос за раз; клиент `/agent/chat` (разбор SSE, обрыв, коды py-ai) | `services/go-api/internal/httpapi/agent_test.go`, `.../aiclient/chat_test.go` |
| Синтетика: файлы совпадают с генератором, грузятся без отбраковки, профили демо-компаний из Postgres совпадают с фикстурами; снапшот новостей: анонс вместо текста, выгрузка → загрузка в чистую БД с теми же id, автозагрузка | `services/go-api/internal/synth`, `.../ingest/snapshot`, `.../ingest/import_test.go`, `.../storage/snapshot_postgres_test.go` |
| Поиск компании администратором: по id, ОКВЭД, словам, только крупные, курсор, моки и Postgres | `services/go-api/internal/httpapi/admin_companies*_test.go` |
| Журнал аудита: запись без блокировки запроса, сброс при остановке, коды ошибок и пользователь в записи, без текста вопроса; дневной лимит по московским суткам на трассах в Postgres | `services/go-api/internal/audit`, `.../quota`, `.../storage/audit_postgres_test.go` |
| `/feed` и `/insights` из Postgres по OpenAPI: сортировка, курсор, фильтр, роль и компания из сессии, скрытые карточки; триггер и upsert таблицы `insights`, поиск по чанкам аналитики | `services/go-api/internal/httpapi/insights_postgres_test.go` |
| Загрузчик CSV: кодировки, разделители, кривые значения, отчёт, загрузка в Postgres | `services/go-api/internal/seed` |
| RBAC: каждая операция из OpenAPI × аноним, пользователь компании, администратор, демо-токены | `services/go-api/internal/httpapi/rbac_test.go` |
| Карточка инсайта: pydantic-модели, JSON Schema на стороне Go, ссылки утверждений на источники | `services/py-ai/tests/unit/test_insight_schema.py`, `services/go-api/internal/aiclient/schema_test.go` |
| Ответы моков и API по OpenAPI | `services/go-api/internal/httpapi/contract_test.go` |
| Оценки карточек: замена и снятие, своя оценка у каждого, только видимые карточки, ошибки тела, CORS для PUT/DELETE; срез для метрик и ограничения `insight_feedback` в Postgres | `services/go-api/internal/feedback`, `.../httpapi/feedback_test.go`, `.../httpapi/feedback_postgres_test.go` |
| Мок LLM для оркестратора (OpenAI-совместимый, без сети и бюджета) | `services/py-ai/tests/fakes/llm.py`, [как подключать](services/py-ai/tests/README.md) |

## Переменные окружения

Все переменные с комментариями — в [.env.example](.env.example); без `.env` работают значения по умолчанию. В Docker адреса между сервисами (`DATABASE_URL`, `AI_SERVICE_URL`, пути к фикстурам и схеме) собирает `docker-compose.yml` — их задавать не нужно.

| Переменная | По умолчанию | Кто читает | Что задаёт |
|---|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | `radar`, `change-me`, `radar` | compose | учётка и имя БД; пароль без символов `@ : / ?` |
| `POSTGRES_PORT`, `API_PORT`, `WEB_PORT` | `5432`, `8080`, `5173` | compose | порты на хосте |
| `DATABASE_URL` | — | go-api, seed, py-ai | строка подключения для запуска вне Docker |
| `API_MOCKS` | `true` в compose | go-api | лента, карточки и профиль из `contracts/fixtures`; `false` — из Postgres (карточки пишет агент; пока их нет, лента пустая); на сервере для жюри — `false` |
| `CHAT_DEMO` | пусто — как `API_MOCKS` | go-api | `true` — ответы чата из утверждений карточки, без LLM; `false` — вопросы разбирает агент py-ai (`POST /agent/chat`), нужны `LLM_*`. `API_MOCKS=true` + `CHAT_DEMO=false` — карточки из фикстур, чат настоящий |
| `AUTH_SESSION_TTL` | `24h` | go-api | срок сессии (до `720h`) |
| `AUTH_DEMO_TOKENS` | `false` | go-api | только для вёрстки: вход без пароля токеном `demo:<company_id>:<role>`; требует `API_MOCKS=true` |
| `CORS_ORIGINS` | `http://localhost:5173` | go-api | откуда браузеру можно ходить в API |
| `ANALYSIS_TIMEOUT` | `4m` | go-api | лимит одной административной проверки новости: агент делает 2–4 вызова LLM (значимость, черновик, доработки), каждый 5–40 с |
| `ASK_TIMEOUT` | `2m` | go-api | лимит одного вопроса по карточке, включая поток шагов агента (от 5s до 5m) |
| `USER_DAILY_TOKEN_LIMIT` | пусто — без лимита | go-api | токенов LLM на пользователя в сутки по Москве — вопросы по карточкам и проверки новостей; считается по `agent_traces`; исчерпан — 429 `quota_exceeded` |
| `AI_SERVICE_URL`, `INSIGHT_SCHEMA_FILE`, `MOCK_FIXTURES_DIR` | заданы в compose | go-api | адрес py-ai, схема карточки, папка фикстур — для `go run` |
| `SEED_DATA_DIR` | `/data` в compose | seed | папка с `raw/` и `synthetic/` |
| `DEMO_AUTH_PASSWORD` | пусто | seed | пароль тестовых учёток (12–1024 байт); пусто — учётки не создаются |
| `LLM_BASE_URL`, `LLM_API_KEY` | пусто | py-ai | OpenAI-совместимый LLM API |
| `LLM_MODEL_CLASSIFY`, `LLM_MODEL_REASONING`, `LLM_MODEL_CHAT`, `EMBEDDINGS_MODEL` | пусто | py-ai | модель на задачу — только из списка кейса |
| `LLM_DAILY_BUDGET_RUB`, `LLM_CACHE_ENABLED` | `500`, `true` | py-ai | дневной бюджет общего ключа, кэш ответов |
| `AGENT_MAX_STEPS`, `AGENT_MAX_CRITIC_ITERATIONS` | `12`, `2` | py-ai | лимиты цикла агента |
| `INGEST_INTERVAL` | `15m` | ingest | интервал обхода источников без своего `interval` в `sources.yaml` (от 1m до 24h) |
| `INGEST_SOURCES_FILE` | `config/sources.yaml`; в Docker — `/app/config/sources.yaml` | ingest | список источников новостей |
| `INGEST_SNAPSHOT_DIR` | в Docker — `/app/snapshot` (`data/news-snapshot`) | ingest | резервный снапшот: загружается при старте, если в БД нет новостей; пусто — не загружается |
| `VITE_API_BASE_URL` | `http://localhost:8080` для `npm run dev`; в образе `web` — `/api` | web (при сборке) | адрес API; задаётся в `services/web/.env.local`, в Docker вшит в сборку |
| `COMPOSE_FILE` | закомментирована | docker compose | на сервере — `docker-compose.yml:deploy/docker-compose.prod.yml`: prod-переопределения и Caddy без `-f` в каждой команде |
| `SITE_ADDRESS` | `:80` | caddy (только на сервере) | домен → HTTPS с сертификатом Let's Encrypt; `:80` — HTTP по IP без домена |

## Сценарий проверки

Пока нет веб-клиента, основной сценарий проходится через API. Когда появится фронт, те же шаги будут на экранах — целевой сценарий ниже.

### Через API (работает сейчас)

Подготовка — стек и тестовые учётки (пароль придумайте сами, 12+ символов):

```bash
docker compose up -d --build --wait
export DEMO_AUTH_PASSWORD='придумайте-свой-пароль'
docker compose run --rm seed -demo-users
API=http://localhost:8080
login() { curl -s -X POST $API/auth/login -H 'Content-Type: application/json' \
  -d "{\"login\":\"$1\",\"password\":\"$DEMO_AUTH_PASSWORD\"}" | sed -E 's/.*"access_token":"([^"]+)".*/\1/'; }
```

| # | Шаг | Команда | Что видно |
|---|---|---|---|
| 1 | API и БД живы | `curl -s $API/health` | `{"status":"ok"}` |
| 2 | Вход финдиректором компании `U_9000001` | `TOKEN=$(login demo_cfo_1)` | токен сессии; неверный пароль — 401 `invalid_credentials` |
| 3 | Кто я | `curl -s $API/me -H "Authorization: Bearer $TOKEN"` | `company_id: U_9000001`, `business_role: cfo` — компания и роль берутся из сессии |
| 4 | «Как мы видим ваш бизнес» | `curl -s $API/company/profile -H "Authorization: Bearer $TOKEN"` | отрасль, масштаб, продукты банка, ВЭД, группа, отрасли контрагентов; `data_gaps` — чего не хватает |
| 5 | Виджет на главной: 3 главных события | `curl -s "$API/feed?limit=3" -H "Authorization: Bearer $TOKEN"` | 3 карточки по убыванию влияния, первая — ключевая ставка (`risk`) |
| 6 | Карточка про ключевую ставку | `curl -s $API/insights/ins_u9000001_key_rate -H "Authorization: Bearer $TOKEN"` | ответы на 6 вопросов кейса; у каждого утверждения `kind` (`fact` / `alfa_view` / `ai_inference`) и `source_ids` |
| 7 | На чём основан вывод | `curl -s $API/insights/ins_u9000001_key_rate/sources -H "Authorization: Bearer $TOKEN"` | новость, страницы обзоров Альфа-Банка, признаки профиля, связи в графе платежей |
| 8 | Как получен вывод | `curl -s $API/insights/ins_u9000001_key_rate/trace -H "Authorization: Bearer $TOKEN"` | план агента, шаги (инструменты, черновик, критик) с найденными источниками и признаками компании, расход токенов; в `API_MOCKS=true` — `data_source: demo_fixture` |
| 9 | Уточняющий вопрос по карточке | `curl -sN -X POST $API/insights/ins_u9000001_key_rate/ask -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"question":"Что это значит для наших кредитов?"}'` | поток SSE: `run_started`, шаги `step` (running → ok), `answer` с утверждениями `fact` / `alfa_view` / `ai_inference`, `done`; в `API_MOCKS=true` — демо-ответ из карточки, пока py-ai не реализовал `/agent/chat` — `error` `ai_not_implemented` |
| 10 | Оценка карточки «полезно / нет» | `curl -s -X PUT $API/insights/ins_u9000001_key_rate/feedback -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"rating":"not_useful","reasons":["obvious"],"comment":"Хочется цифр по нашему долгу"}'`, затем `curl -s $API/insights/ins_u9000001_key_rate/feedback -H "Authorization: Bearer $TOKEN"` | сохранённая оценка; повторный `PUT` её заменяет, `DELETE` снимает (204). Оценки — в `insight_feedback` для метрик качества |
| 11 | Чужие данные недоступны | `curl -s $API/insights/ins_u9000002_key_rate -H "Authorization: Bearer $TOKEN"`; то же для `"$API/feed?role=owner"` | 404 — карточка другой компании; 403 — роль задаётся учётной записью |
| 12 | Другой клиент — другая лента | `curl -s $API/feed -H "Authorization: Bearer $(login demo_cfo_3)"` | та же новость о ставке ниже и с другим выводом |
| 13 | Администратор выбирает компанию | `ADMIN=$(login demo_admin)`, затем `curl -s "$API/admin/companies?large=true&limit=5" -H "Authorization: Bearer $ADMIN"` и `curl -s $API/admin/companies/U_9000001/profile -H "Authorization: Bearer $ADMIN"` | крупные компании по убыванию выручки; профиль выбранной — тот же, что видит её пользователь |
| 14 | Своя новость (администратор) | `ADMIN=$(login demo_admin)`, затем `curl -si -X POST $API/admin/analyses -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' -d '{"company_id":"U_9000001","role":"cfo","title":"ЦБ сохранил ставку","text":"Совет директоров Банка России сохранил ключевую ставку на уровне 14% годовых."}'` | 202 и `Location`; `GET` по нему — статус проверки. Пока Python-агент не подключён, проверка завершается `ai_not_implemented` |
| 15 | Выход | `curl -s -X POST $API/auth/logout -H "Authorization: Bearer $TOKEN"` | 204; тот же токен на `/me` — 401 |

При `API_MOCKS=true` (по умолчанию в compose) лента, карточки и профиль — демо-фикстуры из `contracts/fixtures` с выдуманными новостями. Вход, сессии, права и очередь проверок — настоящие, в Postgres.

Каждый ответ несёт `X-Request-Id`; все шаги сценария видны в журнале аудита:

```bash
docker compose exec postgres psql -U radar -c "SELECT at, kind, action, status, http_status, user_id, details FROM audit_events ORDER BY id DESC LIMIT 20"
```

Сбор новостей идёт независимо от `API_MOCKS`: сервис `ingest` после старта обходит ленты и дальше повторяет обход по расписанию.

```bash
docker compose logs ingest | tail          # «источник обойдён … new=…» по каждой ленте
docker compose exec postgres psql -U radar -c "SELECT id, last_success_at, next_run_at, consecutive_failures, last_new FROM ingest_sources ORDER BY id"
docker compose exec postgres psql -U radar -c "SELECT count(*) AS news, count(DISTINCT cluster_id) AS events FROM news"
docker compose run --rm ingest -dry-run   # что сейчас отдают ленты, без записи в БД
```

### Целевой сценарий в интерфейсе (День 6)

По [демо-скрипту](docs/product/README.md): вход финдиректором → виджет на главной → профиль компании → карточка про ключевую ставку → вопрос в чат → панель «Как получен вывод» → смена клиента → своя новость.

## Где в репозитории закрывается каждый критерий кейса

| # | Критерий | Где |
|---|---|---|
| 1 | Бизнес-контекст и отбор под клиента | `py-ai/.../profiles`, `py-ai/.../ranking` |
| 2 | Содержательная интерпретация, не пересказ | `py-ai/.../agent`, `py-ai/prompts` |
| 3 | Позиция Альфа-Банка и разделение «банк / AI» | `py-ai/.../research`, `contracts/schemas` (поле `kind`), `web/.../insight-card` |
| 4 | Связь выводов с первоисточниками | `contracts/schemas` (поле `source_ids`), `py-ai/.../agent/critic` |
| 5 | Устойчивость на новых новостях | `ml/eval`, `web/.../add-news`, `go-api/.../ingest/sources` |
| 6 | Полный пользовательский сценарий | `services/web`, `docs/product` |
| 7 | Масштабирование и сопровождение | `docs/scaling` |
| 8 | Метрики и мониторинг качества | `docs/quality`, `ml/eval`, `go-api/.../feedback` (оценки пользователей) |
| 9 | Точка входа на главной Альфа-Бизнеса | `web/.../pages/home`, `web/.../widgets/radar-widget` |
| 10 | Уточняющие вопросы, другой разрез, первоисточник | `web/.../widgets/chat`, `web/.../widgets/sources-panel`, `go-api/.../chat` |
| 11 | Агентная логика | `py-ai/.../agent` |
| 12 | Трассируемость | `py-ai/.../agent/trace`, `go-api/.../audit`, `web/.../widgets/trace-panel` |

## Правила работы

- В `main` — только через PR с аппрувом одного человека (шаблон: `.github/pull_request_template.md`). Защиту ветки включает `bash scripts/protect-main.sh` (нужен `gh` под админом репозитория).
- Маленькие коммиты каждый день: история коммитов проверяется на сдаче.
- Перед дедлайном ставим тег `v1.0`, доступ к репозиторию — аккаунту жюри `alfa-hack-2026`.
