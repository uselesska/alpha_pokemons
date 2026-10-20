# httpapi — HTTP-слой

Роутер и хендлеры по `contracts/openapi/public-api.yaml`, сериализация ответов и ошибок в едином формате.

- `middleware/` — авторизация, аудит, лимиты, request id, CORS.
- `sse/` — проксирование SSE-потока шагов агента из py-ai во фронт.
