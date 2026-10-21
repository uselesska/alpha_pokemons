# httpapi/middleware

Цепочка для каждого запроса (код — в пакете `httpapi`, отдельный пакет не понадобился):

1. request id — сквозной идентификатор `X-Request-Id`, уходит в py-ai и в трассу (`../observe.go`);
2. авторизация — проверка токена, в контекст кладутся `user_id`, `role`, `company_id` (`authenticated`, `protected` в `../middleware.go`);
3. лимиты — `internal/quota`: проверяются в хендлерах, которые запускают агента (`/insights/{id}/ask`, `/admin/analyses`), а не на каждом маршруте;
4. аудит — `internal/audit`: кто, какой эндпоинт, результат, длительность, код ошибки (`../observe.go`);
5. CORS для фронта (`cors` в `../middleware.go`).
