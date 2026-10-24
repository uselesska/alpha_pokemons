# THIRD_PARTY_NOTICES

Перечень сторонних компонентов, требуемый форматом сдачи кейса. Заполняем по мере подключения: новый компонент добавляет тот, кто его подключил, в том же PR.

## Языковые модели (LLM)

Только из списка, разрешённого кейсом (Приложение 3). Модель для каждой задачи задаётся переменной окружения (`LLM_MODEL_*` в `.env.example`).

| Модель | Для какой задачи используем | Провайдер / доступ |
|---|---|---|
| TODO | | |

## Модели эмбеддингов

| Модель | Лицензия | Где используется |
|---|---|---|
| TODO | | |

## Библиотеки

Полные списки зафиксированы в lock-файлах: `services/go-api/go.sum`, `services/py-ai/uv.lock`, `services/web/package-lock.json`. Здесь — ключевые зависимости и их лицензии.

| Компонент | Версия | Лицензия | Где |
|---|---|---|---|
| codeberg.org/readeck/go-readability/v2 | 2.1.3 | MIT | `cmd/parser` — извлечение основного текста и метаданных статьи, без символьного лимита тела |
| pgx | 5.11.0 | MIT | `services/go-api` — драйвер Postgres |
| golang.org/x/net | 0.57.0 | BSD-3-Clause | `services/go-api` — HTML-парсер и определение кодировки новостей |
| golang.org/x/text | 0.40.0 | BSD-3-Clause | `services/go-api` — кодировки CSV и новостей |
| santhosh-tekuri/jsonschema | 6.0.3 | Apache-2.0 | `services/go-api` — проверка AI-карточек и контракт-тесты API |
| gopkg.in/yaml.v3 | 3.0.1 | MIT / Apache-2.0 | `services/go-api` — список источников `config/sources.yaml`; в тестах — чтение `public-api.yaml` |
| FastAPI | 0.156.1 | MIT | `services/py-ai` — HTTP API |
| Uvicorn | 0.54.0 | BSD-3-Clause | `services/py-ai` — ASGI-сервер |
| Pydantic / pydantic-settings | 2.14.1 / 2.16.1 | MIT | `services/py-ai` — схемы и настройки |
| HTTPX | 0.28.1 | BSD-3-Clause | `services/py-ai` — HTTP-клиент |
| psycopg | 3.3.6 | LGPL-3.0 | `services/py-ai` — драйвер Postgres |
| pgvector-python | 0.5.1 | MIT | `services/py-ai` — типы pgvector |

## Инфраструктура (Docker-образы)

| Образ | Версия | Лицензия |
|---|---|---|
| pgvector/pgvector (PostgreSQL + pgvector) | 0.8.1-pg17 | PostgreSQL License |
| migrate/migrate (golang-migrate) | v4.19.0 | MIT |
| nginx | 1.28.0-alpine | BSD-2-Clause |
| Caddy (reverse proxy на сервере, `deploy/`) | 2.10.2-alpine | Apache-2.0 |
| golang, python, alpine | 1.25.7 / 3.13.7 / 3.22 | BSD-3-Clause / PSF / MIT и др. |
| uv | 0.8.22 | MIT / Apache-2.0 |

На сервере Caddy получает TLS-сертификат у Let's Encrypt (ISRG) по протоколу ACME — внешний сервис, данные решения туда не передаются.

## Инструменты разработки и CI

В образы и работающее решение не входят: только проверка кода в GitHub Actions и локально.

| Компонент | Версия | Лицензия | Где |
|---|---|---|---|
| golangci-lint | 2.11.4 | GPL-3.0 | линтеры `services/go-api` |
| Ruff | из `uv.lock` | MIT | линтер и форматтер `services/py-ai` |
| pytest | из `uv.lock` | MIT | тесты `services/py-ai` |
| actions/checkout, actions/setup-go | v5, v6 | MIT | `.github/workflows/ci.yml` |
| golangci/golangci-lint-action | v8 | MIT | `.github/workflows/ci.yml` |
| astral-sh/setup-uv | v6 | MIT | `.github/workflows/ci.yml` |
| docker/setup-buildx-action, docker/build-push-action | v3, v6 | Apache-2.0 | `.github/workflows/ci.yml` — сборка образов без публикации |

## Источники новостей

Ленты собирает `cmd/ingest` по списку [`services/go-api/config/sources.yaml`](services/go-api/config/sources.yaml); id источника в таблице — id в конфиге. Новый источник добавляется в конфиг и сюда в одном PR.

Как используем материалы всех источников: забираем публичную RSS-ленту по расписанию (раз в 10–15 минут условным GET с честным `User-Agent`), храним заголовок, анонс или текст из ленты, дату и ссылку. Текст нужен только для внутренней разметки и поиска; пользователю показываем заголовок, короткую цитату-обоснование и ссылку на первоисточник с названием издания. Полные тексты не перепубликуем и в git не кладём. Права на материалы принадлежат изданиям.

> Список собран Бэкендом 1 из доступных лент, чтобы запустить ингест. Условия использования каждого издания сверяет продакт (задача 1 продакта в плане); не подтвердившийся источник выключаем в конфиге (`enabled: false`).

| Источник (id в конфиге) | Способ получения | Условия использования |
|---|---|---|
| Банк России — пресс-релизы (`cbr_press`) | RSS https://www.cbr.ru/rss/RssPress | Официальные сообщения регулятора; в ленте «© Банк России»; цитируем со ссылкой на Банк России и материал на cbr.ru |
| Банк России — события и комментарии (`cbr_events`) | RSS https://www.cbr.ru/rss/eventrss | То же |
| Интерфакс (`interfax`) | RSS https://www.interfax.ru/rss.asp | Публичная RSS-лента издания; заголовок, анонс и ссылка на материал |
| РБК (`rbc`) | RSS https://rssexport.rbc.ru/rbcnews/news/30/full.rss | Публичная RSS-лента (полный текст в ленте используем только для разметки); заголовок, цитата и ссылка |
| Коммерсантъ, раздел «Экономика» (`kommersant_economics`) | RSS https://www.kommersant.ru/RSS/section-economics.xml | Публичная RSS-лента; в ленте «© 1991–2026, АО «Коммерсантъ»»; заголовок, анонс и ссылка |
| Ведомости, рубрика «Экономика» (`vedomosti_economics`) | RSS https://www.vedomosti.ru/rss/rubric/economics | Публичная RSS-лента издания; заголовок, анонс и ссылка |
| ПРАЙМ (`prime`) | RSS https://1prime.ru/export/rss2/index.xml | Публичная RSS-лента агентства; в ленте «© ПРАЙМ»; заголовок, анонс и ссылка |
| Lenta.ru, раздел «Экономика» (`lenta_economics`) | RSS https://lenta.ru/rss/news/economics | Публичная RSS-лента издания; заголовок, анонс и ссылка |
| Финмаркет (`finmarket`) | RSS https://www.finmarket.ru/rss/mainnews.asp | Публичная RSS-лента издания; заголовок, анонс и ссылка |

## Датасеты

| Датасет | Источник | Где лежит |
|---|---|---|
| Обезличенные данные о юрлицах, связях с физлицами и платежах | Организаторы кейса | `data/raw` |
| Аналитические материалы ЦМИ Альфа-Банка (9 обзоров) | Организаторы кейса | `data/alfa-research` |
| Синтетические данные и тестовые учётки | Сгенерированы командой (`services/go-api/internal/synth`): демо-компании под фикстуры, фон — по агрегированным долям данных организаторов, без их строк | `data/synthetic` |
| Резервный снапшот новостей | Собран нашим ингестом из источников выше | `data/news-snapshot` |
| Сохранённые RSS/Atom-ленты для тестов парсера | Сгенерированы командой: структура реальных лент, тексты новостей синтетические | `services/go-api/internal/ingest/sources/testdata` |

## Смоделированные интеграции

| Что смоделировано | Как |
|---|---|
| Интернет-банк Альфа-Бизнес (вход, главная страница) | Макет во фронтенде `services/web`, без подключения к реальным системам банка |
| Карточки инсайтов до готовности агента | Фикстуры `contracts/fixtures`: новости и данные демо-компаний выдуманы, позиции банка пересказывают только заголовки материалов кейса |
| Трасса агента и ответы чата до готовности агента (`API_MOCKS=true`) | Собраны go-api из карточки-фикстуры (`internal/mockdata/agent.go`): трасса помечена `data_source = demo_fixture`, ответ чата — строкой в `data_gaps`; AI не вызывается |
| TODO | |
