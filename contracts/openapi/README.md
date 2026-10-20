# openapi — публичный API (web ↔ go-api)

[`public-api.yaml`](public-api.yaml) (OpenAPI 3.1). Его же отдаём жюри как описание API и показываем в Swagger UI. Карточка инсайта — `$ref` на [`../schemas/insight.schema.json`](../schemas/README.md).

| Группа | Эндпоинты | Статус |
|---|---|---|
| Сервис | `GET /health` | готово |
| Лента | `GET /feed?role=&impact=&limit=&cursor=` — карточки, отсортированные по силе влияния | контракт + моки |
| Инсайты | `GET /insights/{id}?role=`, `GET /insights/{id}/sources` | контракт + моки |
| Инсайты | `GET /insights/{id}/trace` — «Как получен вывод» | план (нужна `trace.schema.json`) |
| Авторизация | `POST /auth/login` (тестовые учётки), `GET /me` — пользователь, роль, компания | план, День 3 |
| Компании | `GET /companies` (переключатель демо-клиентов), `GET /companies/{id}/profile` — «Как мы видим ваш бизнес» | план, День 2 |
| Чат | `POST /insights/{id}/chat` → SSE-поток шагов агента и ответа | план, День 4 |
| Новости | `POST /news` — добавить новость по ссылке или тексту, ответ — SSE построения карточки | план, День 4 |

Моки: go-api с `API_MOCKS=true` (по умолчанию в `docker-compose.yml`) отдаёт `/feed` и `/insights` из [`../fixtures`](../fixtures/README.md); там же — демо-токены и сценарии `X-Mock-Scenario`. Ответы моков проверяются по этому файлу тестом `services/go-api/internal/httpapi/contract_test.go`.

Формат событий SSE будет описан в `../schemas/` (agent-event).
