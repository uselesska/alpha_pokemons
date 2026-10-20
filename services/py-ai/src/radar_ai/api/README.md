# api — внутренний HTTP API

Эндпоинты из `contracts/internal-api`: `/enrich`, `/agent/insight`, `/agent/chat`, `/feed/precompute`, `/health`. Длинные операции отдают SSE-поток событий агента по `contracts/schemas/agent-event`. Идентификаторы пользователя и компании принимаются только из полей, которые заполняет go-api.
