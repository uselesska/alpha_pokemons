# Радар влияния — новостная аналитика для крупного бизнеса

Хакатон «Альфа Будущее», кейс Альфа-Банка. Сервис для ЛПР крупных компаний (выручка > 15 млрд ₽): отбирает события, значимые для конкретной компании и роли пользователя, и объясняет их влияние с учётом аналитики Альфа-Банка. Это не новостная лента и не пересказ: каждая карточка отвечает на 6 вопросов кейса, а каждое утверждение помечено как факт, позиция банка или вывод AI и ведёт к источнику.

> **Статус.** Готовы контракт карточки инсайта ([contracts/schemas](contracts/schemas/README.md)) и публичного API ([contracts/openapi](contracts/openapi/README.md)), загрузка CSV кейса в Postgres (`cmd/seed`), моки `/feed` и `/insights` из фикстур для фронта ([contracts/fixtures](contracts/fixtures/README.md)), вход/выход и `/me` с сессиями Postgres, фактический профиль компании `/company/profile` (Postgres и демо-фикстуры). Агента и фронта ещё нет. Разделы «Запуск» и «Сценарий проверки» заполняем по ходу работы — к сдаче README должен закрывать все пункты формата сдачи кейса.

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

Лента демо-клиентов считается агентом в фоне и лежит в БД; вживую агент запускается для чата и для новости, добавленной жюри. Подробнее: [docs/architecture](docs/architecture/README.md).

## Структура репозитория

```
.
├── README.md                ← точка входа для жюри (этот файл)
├── THIRD_PARTY_NOTICES.md   ← сторонние библиотеки, модели, источники, датасеты, смоделированные интеграции
├── .env.example             ← все переменные окружения с комментариями
├── docker-compose.yml       ← единый запуск: postgres (pgvector), migrate, go-api, py-ai, web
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
└── .github/                 ← шаблон PR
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

## Запуск

Требования: Docker 24+ с Compose v2.24+. Больше ничего ставить не нужно — Go и Python живут в образах.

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
| `py-ai` | AI-сервис (FastAPI) | только внутри сети `radar-net` |
| `go-api` | API/BFF; пока `API_MOCKS=true`, `/feed` и `/insights` отдают фикстуры | http://localhost:8080/health, http://localhost:8080/feed |
| `web` | Заглушка фронтенда (nginx) | http://localhost:5173 |

У каждого сервиса есть healthcheck; `go-api` и `py-ai` отвечают 200 на `/health`, только если доступна БД. Сбросить БД: `docker compose down -v`.

Зафиксированные версии:

| Что | Где зафиксировано |
|---|---|
| Go 1.25.7 | `services/go-api/Dockerfile`, `go.mod`; зависимости — `go.sum` |
| Python 3.13.7, uv 0.8.22 | `services/py-ai/Dockerfile`, `pyproject.toml`, `.python-version`; зависимости — `uv.lock` |
| Postgres, pgvector, nginx, migrate | теги образов в `docker-compose.yml` |

Данные организаторов в git не лежат: положите три CSV в `data/raw` (см. [data/raw/README.md](data/raw/README.md)) — `seed` загрузит их при следующем `docker compose up`. Как обрабатываются кривые значения — [cmd/seed](services/go-api/cmd/seed/README.md).

Тесты: `go test ./...` в `services/go-api` (контракт-тест моков по OpenAPI; интеграционный тест загрузки — с `TEST_DATABASE_URL`), `uv run pytest` в `services/py-ai` (модели ↔ JSON Schema ↔ фикстуры).

Вход: `POST /auth/login` с JSON `login` и `password`; логины `demo_cfo_1`, `demo_owner_1`, `demo_treasurer_1`, `demo_cfo_2`, `demo_cfo_3`, `demo_admin`. Пароль — заданный вами `DEMO_AUTH_PASSWORD`. Полученный `access_token` передавать в `Authorization: Bearer <access_token>` для `GET /me`, `/feed`, `/insights/...` и `POST /auth/logout`. Подробнее: [авторизация](services/go-api/internal/auth/README.md).

`API_MOCKS=true` включает только фикстуры данных. Вход обязателен; старые демо-токены и запросы без токена доступны только при явном `AUTH_DEMO_TOKENS=true` (для вёрстки, login/logout в этом режиме отключены).

`GET /company/profile` с тем же Bearer-токеном возвращает отрасль, масштаб, регион, продукты банка, ФТС, группу и агрегаты отраслей контрагентов. При `API_MOCKS=true` это явно помеченные демо-профили; при `false` — данные загруженной компании из Postgres (404, если компания пользователя отсутствует в справочнике). Подробности и значения `null` — [профиль компании](services/go-api/internal/companies/README.md).

Для `demo_admin`: `POST /admin/analyses` с `company_id`, `role` и `link` либо `title`+`text` создаёт проверку (202 и Location). `GET /admin/analyses/{analysis_id}` возвращает состояние и результат. Go-очередь в Postgres и загрузчик готовы, но Python пока не реализует `/agent/insight`: текущая проверка не выдаст AI-рекомендацию и завершится понятной ошибкой. Следующий этап — подключить Python по [контракту](contracts/internal-api/ai-api.yaml). Подробнее: [административный анализ](services/go-api/internal/analyses/README.md).

> TODO: синтетические CSV (`data/synthetic`), сборка настоящего фронтенда вместо заглушки, `package-lock.json`.

## Переменные окружения

Полный список с пояснениями — в [.env.example](.env.example).

## Сценарий проверки

> TODO (День 6). Пошаговый сценарий для жюри по [демо-скрипту](docs/product/README.md): вход финдиректором → виджет на главной → профиль компании → карточка про ключевую ставку → вопрос в чат → панель «Как получен вывод» → смена клиента → своя новость.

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
| 8 | Метрики и мониторинг качества | `docs/quality`, `ml/eval` |
| 9 | Точка входа на главной Альфа-Бизнеса | `web/.../pages/home`, `web/.../widgets/radar-widget` |
| 10 | Уточняющие вопросы, другой разрез, первоисточник | `web/.../widgets/chat`, `web/.../widgets/sources-panel`, `go-api/.../chat` |
| 11 | Агентная логика | `py-ai/.../agent` |
| 12 | Трассируемость | `py-ai/.../agent/trace`, `go-api/.../audit`, `web/.../widgets/trace-panel` |

## Правила работы

- В `main` — только через PR с аппрувом одного человека (шаблон: `.github/pull_request_template.md`). Защиту ветки включает `bash scripts/protect-main.sh` (нужен `gh` под админом репозитория).
- Маленькие коммиты каждый день: история коммитов проверяется на сдаче.
- Перед дедлайном ставим тег `v1.0`, доступ к репозиторию — аккаунту жюри `alfa-hack-2026`.
