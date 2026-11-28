# Радар влияния — новостная аналитика для крупного бизнеса

[![CI](https://github.com/uselesska/alpha_pokemons/actions/workflows/ci.yml/badge.svg)](https://github.com/uselesska/alpha_pokemons/actions/workflows/ci.yml)

Хакатон «Альфа Будущее», кейс Альфа-Банка ([условия](docs/case/case.md)). Сервис для ЛПР крупных компаний (выручка > 15 млрд ₽) внутри интернет-банка Альфа-Бизнес. Он собирает новости, отбирает события, значимые для конкретной компании и роли пользователя, и объясняет их влияние с учётом аналитики Альфа-Банка. Это не новостная лента и не пересказ:

- каждая карточка отвечает на 6 вопросов кейса — что произошло, почему это важно вам, последствия, что делать, как оценивает банк, на чём основан вывод;
- каждое утверждение помечено как **факт**, **позиция Альфа-Банка** или **вывод AI** и ведёт к источнику: цитате новости, странице обзора банка, признаку профиля компании;
- у каждой карточки и каждого ответа чата есть трасса «Как получен вывод»: шаги агента, использованные источники и признаки компании, токены.

## Как это работает

```
 Новостные ленты (ЦБ, Интерфакс, РБК, Ведомости, …)
        │ news-collector (Go, cmd/parser) — полные тексты, без LLM
        ▼
 Postgres + pgvector ◄────────────────────────────────────────────────────────────┐
  news_input_versions         recommendation-worker (Python, ml/mvp_integration)  │
        │                     1. Discovery: быстрый отбор пар «новость × компания» по 115 профилям, без LLM
        └──────────────────►  2. Extraction: событие и дословные цитаты-факты (LLM, один раз на новость)
                              3. Semantic: есть ли у этой компании канал влияния (LLM, один раз на пару)
                              4. Analyst по роли + аналитика банка → Gate (проверки ссылок/цитат/чисел) → Critic (LLM)
                              5. Публикация карточки и трассы после автоматических проверок ────┘
        ▲
 Web (React, макет Альфа-Бизнеса) ──/api──► go-api (Go): вход, роли, лента, карточки, трассы, аудит, лимиты
                                  ──/review-api──► py-ai: статус подготовки ленты, «проверить новые новости»
 go-api ──► py-ai (FastAPI): вопрос по карточке — агент radar_ai (план → инструменты → черновик → критик → доработка),
                            проверка новости администратором — через ту же ML-очередь
```

Go отвечает за всё, что смотрит наружу (API, авторизация, аудит, сбор новостей), Python — за всё, что думает. Общая БД — Postgres с pgvector. Модели — только из Приложения 3 кейса: ML-конвейер использует GLM-5.3-Flash, чат — `LLM_MODEL_CHAT` / `LLM_MODEL_CLASSIFY`. Подробнее: [docs/architecture](docs/architecture/README.md).

**Персонализация.** Профиль компании ([ml/company_profiles_v1](ml/company_profiles_v1/README.md)) строится из данных кейса: отрасль (ОКВЭД), регион, численность, продукты банка, ВЭД и страны, выручка и место в отрасли по выборке, группа компаний, отрасли покупателей и поставщиков по графу платежей. Эти признаки получает модель, и на них ссылаются выводы карточки. Пять ролей (собственник, гендиректор, финдиректор, главбух, казначей) получают разные выводы и вопросы по одному событию.

**Аналитика Альфа-Банка.** Ключевые тезисы девяти обзоров из Приложения 2 — [data/alfa-research/excerpts.json](data/alfa-research/excerpts.json): короткие дословные выдержки со ссылкой на документ и страницу. Конвейер подбирает их к событию по теме и свежести, а более поздний взгляд банка заменяет ранний. В карточке они показываются отдельным блоком «Как это оценивает Альфа-Банк» с меткой «Позиция Альфа-Банка». В чате тот же набор доступен инструменту `search_alfa_research`.

## Требования

| Что | Версия | Зачем |
|---|---|---|
| Docker Engine | 24+ | все сервисы — в образах |
| Docker Compose | v2.24+ | `env_file` с `required: false`, `!reset` в prod-конфиге |
| Свободные порты | 5432, 8080, 5173 | Postgres, API, веб; меняются через `POSTGRES_PORT`, `API_PORT`, `WEB_PORT` |
| Ключ шлюза LLM хакатона | модели из Приложения 3 | ML-воркер и чат; без ключа работают вход, профили, демо-карточки и чат по ним (ответ из утверждений карточки) |
| Исходящий HTTPS | — | сбор новостей и вызовы LLM |

Для разработки без Docker: Go 1.25.7, Python 3.13 и uv 0.8.22, Node 24, golangci-lint v2.11.4, Postgres 17 с pgvector.

## Запуск

```bash
cp .env.example .env
# в .env задать две переменные: DEMO_AUTH_PASSWORD (12+ символов) и LLM_API_KEY (ключ шлюза хакатона);
# адрес шлюза и id моделей из Приложения 3 в .env.example уже заполнены
docker compose up -d --build --wait
```

Открыть http://localhost:5173, выбрать компанию и роль, ввести `DEMO_AUTH_PASSWORD`.

### Ключ LLM для проверки

Сервис работает только с моделями из Приложения 3 через шлюз хакатона `https://changellenge.up.railway.app/v1` (OpenAI-совместимый, `LLM_BASE_URL`). Ключ в репозиторий не коммитим.

| Вариант | Что нужно | Что работает |
|---|---|---|
| Свой ключ шлюза (ключ организаторов или любой участника) | `LLM_API_KEY` в `.env` | всё: сбор новостей → отбор → карточки по свежим новостям, чат-агент, проверка новости администратором |
| Без ключа | ничего | вход, профили, **демо-карточки с трассами** (результат реального прогона конвейера, `data/demo-snapshot`), чат по ним — ответ из проверенных утверждений карточки без модели. Кабинет честно пишет, что анализ новых публикаций недоступен |

Расход ограничен: ML-воркер делает не больше `ML_MAX_LIVE_REQUESTS` платных запросов (по умолчанию 300) на `ML_RUN_ID`, одинаковые запросы берутся из кэша бесплатно. Сквозной прогон «вход → 2 новости → карточка» стоит единицы запросов.

| Сервис | Что делает |
|---|---|
| `postgres` | Postgres 17 + pgvector 0.8.1, данные в volume `pgdata` |
| `migrate` | разово применяет `services/go-api/migrations` |
| `seed` | разово грузит CSV кейса из `data/raw` (если их нет — синтетику из `data/synthetic`) |
| `ml-seed` | 115 профилей компаний, их замороженные версии, учётки `mvp_<id>_<роль>` и `mvp_admin`, выдержки аналитики банка, демо-карточки с трассами |
| `news-collector` | сразу и затем каждые 15 минут собирает полные тексты новостей в `news_input_versions`; если источники недоступны и новостей в БД нет — загружает снимок [data/news-ml-snapshot](data/news-ml-snapshot/README.md) |
| `recommendation-worker` | ML-конвейер: события → связь с компанией → карточки ролей → публикация |
| `py-ai` | AI-сервис: агент чата, проверка новости, статус подготовки ленты |
| `go-api` | публичный API: http://localhost:8080/health |
| `web` | фронтенд на nginx: http://localhost:5173, `/api/` → go-api |

**Данные кейса.** CSV организаторов в git не лежат: положите `df_Uid_data_hack.csv`, `df_Fid_Uid_link_hack.csv`, `df_Uid_payment_hack.csv` в `data/raw/` ([как](data/raw/README.md)). Тогда `seed` загрузит их, а профиль компании покажет и граф платежей. Без них грузится синтетика, а 115 компаний кейса берутся из готовых профилей `ml/company_profiles_v1/results` (без контрагентов в `/company/profile`; модель контрагентов видит из профиля в любом случае).

**Первые карточки.** Для демо-компаний лента не пустая сразу: `ml-seed` загружает демо-карточки из [data/demo-snapshot](data/demo-snapshot/README.md) — сохранённый результат реального прогона конвейера с трассами (`DEMO_SNAPSHOT=0` — не загружать). Новые карточки строятся из свежих новостей: сборщик сохраняет статьи сразу после старта и затем каждые 15 минут. Первый вход в компанию без карточек запускает подбор для её роли; кнопка «Проверить новые новости» в кабинете — следующий подбор (2 новости за раз). Конвейер честно отказывает, если связь новости с компанией не подтверждается, — поэтому часть подборов заканчивается «недостаточно данных». Расход ограничен `ML_MAX_LIVE_REQUESTS` (по умолчанию 300 запросов на `ML_RUN_ID`), повторные запросы берутся из кэша бесплатно.

Сбросить всё: `docker compose down -v`. Внешний сервер: те же команды плюс [deploy/docker-compose.prod.yml](deploy/docker-compose.prod.yml) и Caddy — [deploy/deploy.md](deploy/deploy.md).

## Сценарий проверки

### В интерфейсе

1. http://localhost:5173 → в поиске компании ввести `U_102920` (оптовая торговля продуктами, Санкт-Петербург) → роль «Финансовый директор» → пароль. Точка входа в сервис на главной Альфа-Бизнеса — блок «Главное для вас на сегодня» и пункт меню «Бизнес-инсайты».
2. В кабинете уже есть демо-карточка по решению ЦБ о ключевой ставке (сохранённый реальный прогон). Кнопка «Проверить новые новости» запускает живой подбор по свежим новостям для этой компании и роли (нужен `LLM_API_KEY`): статус обработки виден в кабинете, новые карточки появляются сами через 2–5 минут, отказ «недостаточно данных» — тоже результат.
3. «Бизнес-инсайты» → карточка: метки «Факт / Позиция Альфа-Банка / Вывод AI», блок «Почему вы это видите» с признаками компании, риски и возможности, действия с продуктами банка, источники со сносками.
4. «Спросить по карточке» → вопрос («Что это значит для наших кредитов?», «А для поставщиков?») → шаги агента видны по мере выполнения, ответ с метками и ссылками.
5. «Как получен вывод» → план, инструменты, проверки Gate и Critic, источники и признаки компании, токены.
6. Оценка «полезно / нет» внизу карточки.
7. Аватар справа вверху → сменить учётку: та же компания в роли «Собственник» или другая компания — `U_49836` (та же отрасль, но без кредитов банка) — другой набор событий и выводов.
8. Выйти и войти как `mvp_admin` → «Компании» → выбрать компанию → «Проверить новость» → вставить текст свежей новости (ссылка необязательна) → роль → результат: опубликованная карточка или честное «недостаточно данных» с объяснением.

### Через API

```bash
API=http://localhost:8080; PW='<ваш DEMO_AUTH_PASSWORD>'
login() { curl -s -X POST $API/auth/login -H 'Content-Type: application/json' \
  -d "{\"login\":\"$1\",\"password\":\"$PW\"}" | sed -E 's/.*"access_token":"([^"]+)".*/\1/'; }
TOKEN=$(login mvp_102920_cfo)
curl -s $API/me -H "Authorization: Bearer $TOKEN"                      # компания и роль из сессии
curl -s $API/company/profile -H "Authorization: Bearer $TOKEN"         # «Как мы видим ваш бизнес»
curl -s "$API/feed?limit=3" -H "Authorization: Bearer $TOKEN"          # карточки по убыванию влияния
ID=<id из ленты>
curl -s $API/insights/$ID -H "Authorization: Bearer $TOKEN"            # 6 блоков, kind и source_ids у каждого утверждения
curl -s $API/insights/$ID/trace -H "Authorization: Bearer $TOKEN"      # трасса
curl -sN -X POST $API/insights/$ID/ask -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"question":"Что это значит для наших кредитов?"}'   # SSE: шаги агента, ответ, done с trace_id
ADMIN=$(login mvp_admin)
curl -si -X POST $API/admin/analyses -H "Authorization: Bearer $ADMIN" -H 'Content-Type: application/json' \
  -d '{"company_id":"U_102920","role":"cfo","title":"…","text":"…"}'   # 202 и Location → GET — результат проверки
```

Каждый ответ несёт `X-Request-Id`; действия пользователя, вызовы инструментов и LLM — в журнале аудита:

```bash
docker compose exec postgres psql -U radar -c "SELECT at, source, kind, action, status, user_id, trace_id FROM audit_events ORDER BY id DESC LIMIT 20"
docker compose exec postgres psql -U radar -c "SELECT status, error, count(*) FROM ml_common_news GROUP BY 1, 2"
```

## Переменные окружения

Все переменные с комментариями — в [.env.example](.env.example); адреса между сервисами собирает `docker-compose.yml`.

| Переменная | По умолчанию | Что задаёт |
|---|---|---|
| `DEMO_AUTH_PASSWORD` | пусто | пароль учёток `mvp_<id>_<роль>` и `mvp_admin` (12–1024 байт); пусто — учётки не создаются |
| `LLM_BASE_URL`, `LLM_API_KEY` | шлюз хакатона, ключ пусто | OpenAI-совместимый шлюз хакатона |
| `LLM_MODEL_CHAT`, `LLM_MODEL_CLASSIFY`, `LLM_MODEL_REASONING` | `qwen/qwen3.6-35b-a3b`, `google/gemma-4-26b-a4b-it`, `z-ai/glm-5.3-flash` | модели чата: ответ, план, запасная |
| `DEMO_SNAPSHOT` | `1` | `0` — не загружать демо-карточки из `data/demo-snapshot` |
| `ML_LLM_MODEL` | пусто | id модели GLM-5.3-Flash на шлюзе, если он отличается от `z-ai/glm-5.3-flash` |
| `ML_RUN_ID`, `ML_MAX_LIVE_REQUESTS` | `radar-live`, `300` | накопительный лимит платных запросов ML-воркера |
| `ML_BACKGROUND_RESERVE`, `ML_BACKGROUND` | `20`, `1` | резерв запросов для пользователей; `0` выключает фоновую подготовку |
| `PARSER_INTERVAL_SECONDS` | `900` | период сбора новостей |
| `API_MOCKS` | `false` | `true` — демо-фикстуры `contracts/fixtures` вместо Postgres (для вёрстки) |
| `ASK_TIMEOUT`, `ANALYSIS_TIMEOUT` | `0s`, `10m` | тайм-аут вопроса по карточке (ноль отключает) и проверки новости |
| `LLM_CHAT_MAX_TOKENS` | `20000` | лимит генерации на один вызов модели мини-чата, включая рассуждение |
| `ML_PRIORITY_LANE` | `1` | проверка новости из админки идёт отдельной полосой ML-воркера параллельно основной очереди; `0` — одна общая полоса |
| `ML_INSIGHT_WAIT_SECONDS` | `570` | сколько py-ai ждёт результат срочной полосы; меньше `ANALYSIS_TIMEOUT` |
| `USER_DAILY_TOKEN_LIMIT` | пусто | токенов LLM на пользователя в сутки (по трассам `agent_traces`) |
| `ASK_MAX_PARALLEL_PER_USER` | `3` | одновременных вопросов одного пользователя с разных входов; с одного входа — один |
| `AUTH_SESSION_TTL`, `CORS_ORIGINS` | `24h`, `http://localhost:5173` | сессии и CORS go-api |
| `POSTGRES_*`, `API_PORT`, `WEB_PORT` | `radar`/`change-me`, `8080`, `5173` | БД и порты |

## Структура репозитория

```
.
├── docker-compose.yml        ← единый запуск
├── .env.example              ← все переменные с комментариями
├── THIRD_PARTY_NOTICES.md    ← библиотеки, модели, источники, данные, смоделированные интеграции
├── contracts/                ← OpenAPI, внутренний API, JSON Schema карточки и событий агента, фикстуры
├── services/
│   ├── go-api/               ← API/BFF, авторизация, аудит, лимиты, сборщик новостей (cmd/parser), загрузка CSV, миграции
│   ├── py-ai/                ← radar_ai: LLM-клиент, агент чата, схема карточки, трассы, очередь воркера
│   └── web/                  ← React: макет Альфа-Бизнеса и экраны сервиса
├── ml/
│   ├── mvp_integration/      ← рантайм: HTTP API, воркер, фоновая подготовка, бюджет, публикация, seed
│   ├── fulltext_recommendations/ ← конвейер «полный текст + профиль + роль → карточка»
│   ├── company_profiles_v1/  ← 115 профилей компаний из данных кейса
│   ├── business_analysis_v1/ ← Analyst, Gate, Critic
│   ├── semantic_feed_v1/     ← проверка канала влияния на компанию
│   ├── alfa_research/        ← подбор позиции банка к событию
│   └── eval/                 ← eval-набор и разметка
├── data/                     ← каталог и выдержки аналитики банка, синтетика, README для данных кейса
├── deploy/                   ← prod-переопределения и Caddy
└── docs/                     ← кейс, архитектура, масштабирование, качество, безопасность, продукт
```

## Где закрывается каждый критерий кейса

| # | Критерий | Где |
|---|---|---|
| 1 | Бизнес-контекст и отбор под клиента | профили — `ml/company_profiles_v1`; признаки для модели — `features()` в `ml/fulltext_recommendations/__init__.py`; Discovery и Semantic — `ml/mvp_integration/background.py`, `ml/semantic_feed_v1` |
| 2 | Интерпретация, а не пересказ | Analyst/Gate/Critic — `ml/business_analysis_v1`, роли — `ml/fulltext_recommendations` |
| 3 | Позиция Альфа-Банка и разделение «банк / AI» | `data/alfa-research/excerpts.json`, `ml/alfa_research`, поле `kind` в `contracts/schemas/insight.schema.json`, блок банка в `services/web/src/pages/InsightPage.jsx` |
| 4 | Связь выводов с первоисточниками | дословные цитаты и `source_ids` — проверки Gate (`ml/business_analysis_v1/gate_v5.py`), проверка ссылок ответа — `services/go-api/internal/chat` |
| 5 | Новые новости, не заготовки | `news-collector`, фоновая подготовка, проверка новости администратором — `ml/mvp_integration/http_api.py` |
| 6 | Полный пользовательский сценарий | `services/web`, [сценарий демо](docs/product/README.md) |
| 7 | Масштабирование и сопровождение | [docs/scaling](docs/scaling/README.md) |
| 8 | Метрики и мониторинг качества | [docs/quality](docs/quality/README.md), оценки `insight_feedback`, `ml/eval` |
| 9 | Точка входа на главной | `services/web/src/pages/CabinetPage.jsx` (блок на главной и пункт меню) |
| 10 | Уточняющие вопросы, другой разрез, первоисточник | агент чата — `services/py-ai/src/radar_ai/agent/chat.py`, фильтр ленты, сноски на источники в карточке |
| 11 | Агентная логика | чат: план → инструменты → черновик → критик → доработка; конвейер: события → применимость → анализ → Gate → Critic с отказом при недостатке данных |
| 12 | Трассируемость | `agent_traces`, `agent_trace_steps`, `audit_events` — `services/py-ai/src/radar_ai/storage/traces.py`, `ml/mvp_integration/trace_bridge.py`; панель «Как получен вывод» |
| огр. 6 | Безопасность AI-компонентов | [docs/security](docs/security/README.md) |

## Тесты и CI

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) на каждый PR и push в `main`: Go (`go mod verify`, golangci-lint, `go test -race` с Postgres), py-ai (`uv sync --locked`, ruff, pytest), web (`npm ci`, oxlint, `vite build`), сборка образов и проверка prod-конфига.

```bash
cd services/go-api && go test ./...
cd services/py-ai && uv sync --locked && uv run ruff check . && uv run pytest
uv run --project services/py-ai pytest ml/mvp_integration ml/fulltext_recommendations ml/alfa_research   # из корня
cd services/web && npm ci && npm run lint && npm run build
```

Интеграционные тесты на Postgres включаются переменной `TEST_DATABASE_URL` (каждый тест работает во временной схеме):
`TEST_DATABASE_URL="postgres://radar:change-me@localhost:5432/radar?sslmode=disable"`.

| Что покрыто | Где |
|---|---|
| Сбор и разбор лент (кодировки, Atom, RDF, ЦБ), нормализация, дедуп, запись версий новостей | `services/go-api/internal/newsparser`, `.../ingest`, `.../storage` |
| Авторизация, RBAC по каждой операции OpenAPI, чужие карточки недоступны | `services/go-api/internal/httpapi/rbac_test.go`, `auth*_test.go` |
| Лента, карточки, трасса, поток `/ask` по JSON Schema, ссылки в никуда отбрасываются | `services/go-api/internal/httpapi`, `.../aiclient`, `.../chat` |
| Агент чата: план, инструменты, критик, доработка, бюджет; запись трассы, токенов по шагам и аудита | `services/py-ai/tests/unit/test_chat_agent.py`, `test_chat_trace.py`, `tests/integration/test_chat_trace_postgres.py` |
| Эндпоинт чата ML-сервиса: агент, фолбэк без LLM и при сбое, SSE и трасса в БД | `ml/mvp_integration/test_chat.py` |
| Шлюз LLM и бюджет: журнал попыток, лимит, ошибки шлюза не тратят лимит | `ml/mvp_integration/test_gateway.py`, `test_live_policy.py` |
| Конвейер: цитаты в источнике, Gate, Critic, публикация, индекс релевантности | `ml/fulltext_recommendations`, `ml/business_analysis_v1`, `ml/mvp_integration/test_publisher.py`, `test_scoring.py` |
| Выдержки банка: соответствие каталогу, тема, свежесть, замещение старого взгляда | `ml/alfa_research/test_curated.py` |
| Оценки карточек, журнал аудита, дневной лимит | `services/go-api/internal/feedback`, `.../audit`, `.../quota` |

## Сдача

- Репозиторий: https://github.com/uselesska/alpha_pokemons, доступ — аккаунту жюри `alfa-hack-2026`.
- Версия на дедлайн — тег `v1.0` (`git tag v1.0 <commit> && git push origin v1.0`).
- Сторонние компоненты, модели, источники и данные — [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- В `main` — только через PR (шаблон: `.github/pull_request_template.md`).
