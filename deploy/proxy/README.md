# deploy/proxy — reverse proxy

[`Caddyfile`](Caddyfile) для сервиса `caddy` из [`docker-compose.prod.yml`](../docker-compose.prod.yml):

- `SITE_ADDRESS` — домен → HTTPS с сертификатом Let's Encrypt и редирект с HTTP; `:80` — HTTP по IP без домена;
- `/api/*` → go-api с отрезанным префиксом; относительный `Location` получает префикс обратно;
- SSE шагов агента идёт без буферизации, сжатие включено только для фронта;
- всё остальное → web; py-ai наружу не публикуется.

Проверить конфиг без запуска стека (из корня репозитория, с `COMPOSE_FILE` из [deploy.md](../deploy.md)):

```bash
docker compose run --rm --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
```

После правки Caddyfile на сервере: `docker compose restart caddy`.
