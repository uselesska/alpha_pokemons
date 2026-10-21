# openapi — публичный API (web ↔ go-api)

[`public-api.yaml`](public-api.yaml) (OpenAPI 3.1). Его же отдаём жюри как описание API и показываем в Swagger UI. Карточка инсайта — `$ref` на [`../schemas/insight.schema.json`](../schemas/README.md).

| Группа | Эндпоинты | Статус |
|---|---|---|
| Сервис | `GET /health` | готово |
| Лента | `GET /feed?role=&impact=&limit=&cursor=` — карточки, отсортированные по силе влияния | контракт + моки |
| Инсайты | `GET /insights/{id}?role=`, `GET /insights/{id}/sources` | контракт + моки |
| Инсайты | `GET /insights/{id}/trace` — «Как получен вывод» | план (нужна `trace.schema.json`) |
| Авторизация | `POST /auth/login`, `POST /auth/logout`, `GET /me` — пользователь, бизнес-роль, компания, права | готово, сессии Postgres |
| Компания | `GET /company/profile` — факты и агрегаты своей компании для экрана «Как мы видим ваш бизнес» | готово: Postgres + демо-фикстуры |
| Компании (админ) | Выбор компании и административный просмотр профиля | план |
| Анализ (админ) | `POST /admin/analyses`, `GET /admin/analyses/{analysis_id}` — предпросмотр новой новости | Go-очередь и клиент готовы; Python-обработчик ещё нужен |
| Уточняющий вопрос | `POST /insights/{id}/ask`, JSON `question`; отдельную историю сообщений пока не вводим | план; контракт ещё нужен |

Моки: go-api с `API_MOCKS=true` (по умолчанию в `docker-compose.yml`) отдаёт `/feed` и `/insights` из [`../fixtures`](../fixtures/README.md), сохраняя настоящий вход. Для старых демо-токенов и запросов без входа требуется отдельное `AUTH_DEMO_TOKENS=true`; в этом режиме login/logout отключены. Ответы моков и авторизации проверяются по схемам этого файла в `services/go-api/internal/httpapi`.

Формат событий SSE будет описан в `../schemas/` (agent-event).

Актуальный общий список API, статусы и структура: [api-overview.md](../../docs/architecture/api-overview.md). Проверка новой новости в текущем MVP — административный `/admin/analyses`; первоначальный черновик пользовательского `/news` пока не включён. Отдельного Swagger UI в HTTP-сервисе пока нет.
