# cmd/api — HTTP-сервер

Поднимает публичный API из `contracts/openapi`: роутер `internal/httpapi`, middleware авторизации, аудита и лимитов, SSE-проксирование потока шагов агента из py-ai во фронт. Отдаёт `/health` для healthcheck в docker-compose.
