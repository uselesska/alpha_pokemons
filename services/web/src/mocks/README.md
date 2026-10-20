# mocks — моки API

Обработчики запросов и примеры ответов строго по `contracts/openapi` и `contracts/schemas`: лента, карточки, профиль, трасса, SSE-поток шагов. Позволяют фронту работать с Дня 1, пока бэкенд не готов. Включаются только в режиме разработки.

Для ленты и карточек уже есть готовые моки на стороне API: `docker compose up` — и go-api на :8080 отдаёт `/feed` и `/insights` из `contracts/fixtures` по контракту (демо-токены, сценарии empty / error / slow — в [contracts/fixtures/README.md](../../../../contracts/fixtures/README.md)). Те же JSON-фикстуры можно брать и для локальных моков.
