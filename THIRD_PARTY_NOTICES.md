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
| pgx | 5.11.0 | MIT | `services/go-api` — драйвер Postgres |
| golang.org/x/text | 0.29.0 | BSD-3-Clause | `services/go-api` — чтение CSV в Windows-1251 (`internal/seed`) |
| santhosh-tekuri/jsonschema | 6.0.3 | Apache-2.0 | `services/go-api` — только тесты: проверка ответов по OpenAPI и JSON Schema |
| gopkg.in/yaml.v3 | 3.0.1 | MIT / Apache-2.0 | `services/go-api` — только тесты: чтение `public-api.yaml` |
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
| golang, python, alpine | 1.25.7 / 3.13.7 / 3.22 | BSD-3-Clause / PSF / MIT и др. |
| uv | 0.8.22 | MIT / Apache-2.0 |

## Источники новостей

| Источник | Способ получения (RSS / API) | Условия использования |
|---|---|---|
| TODO | | |

## Датасеты

| Датасет | Источник | Где лежит |
|---|---|---|
| Обезличенные данные о юрлицах, связях с физлицами и платежах | Организаторы кейса | `data/raw` |
| Аналитические материалы ЦМИ Альфа-Банка (9 обзоров) | Организаторы кейса | `data/alfa-research` |
| Синтетические данные и тестовые учётки | Сгенерированы командой | `data/synthetic` |
| Резервный снапшот новостей | Собран нашим ингестом из источников выше | `data/news-snapshot` |

## Смоделированные интеграции

| Что смоделировано | Как |
|---|---|
| Интернет-банк Альфа-Бизнес (вход, главная страница) | Макет во фронтенде `services/web`, без подключения к реальным системам банка |
| Карточки инсайтов до готовности агента | Фикстуры `contracts/fixtures`: новости и данные демо-компаний выдуманы, позиции банка пересказывают только заголовки материалов кейса |
| TODO | |
