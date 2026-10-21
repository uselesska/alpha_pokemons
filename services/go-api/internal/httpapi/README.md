# httpapi — HTTP-слой

Роутер и хендлеры по `contracts/openapi/public-api.yaml`, сериализация ответов и ошибок в едином формате (problem+json с `code`).

| Файл | Что |
|---|---|
| `router.go` | маршруты и зависимости (`Deps`): маршрут регистрируется, только если его зависимость задана |
| `middleware.go` | авторизация (`authenticated`, `protected`), сценарии моков `X-Mock-Scenario`, CORS |
| `observe.go` | `X-Request-Id` на каждый ответ и запись запроса в журнал аудита ([audit](../audit/README.md)) |
| `insights.go` | `/feed`, `/insights/{id}`, `/insights/{id}/sources` |
| `agent.go` | `/insights/{id}/trace` и `/insights/{id}/ask` — поток SSE ([sse](sse/README.md), [chat](../chat/README.md)) |
| `auth.go`, `companies.go`, `analyses.go` | вход и выход, профиль компании, административные проверки |

`middleware/` и `sse/` — только описания: код лежит в пакете `httpapi`, отдельные пакеты не понадобились.
