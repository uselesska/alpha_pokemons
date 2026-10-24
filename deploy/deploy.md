# Деплой на внешний сервер

Сервер запускает тот же `docker-compose.yml`, что и локально, плюс переопределения [`docker-compose.prod.yml`](docker-compose.prod.yml) и reverse proxy Caddy ([`proxy/Caddyfile`](proxy/Caddyfile)). Наружу открыт только Caddy на 80/443; после настройки `.env` выкатка — одна команда `docker compose up -d --build --wait`.

```
Интернет ──80/443──► caddy ──/api/*──► go-api ──► py-ai
                       └──── /* ─────► web
          postgres, migrate, seed, ingest — только внутри сети radar-net
```

## Сервер

| Что | Значение |
|---|---|
| Провайдер, IP, домен | TODO: заполнить после выбора сервера |
| У кого SSH-доступ | TODO |
| ОС и ресурсы | Linux x86_64 (arm64 не проверяли); от 2 vCPU и 4 ГБ RAM с данными организаторов; 20 ГБ диска |
| ПО | Docker Engine 24+ и Compose v2.24+ ([установка](https://docs.docker.com/engine/install/)), git |
| Сеть | входящие 22, 80, 443/TCP и 443/UDP (HTTP/3, необязательно); исходящий HTTPS — ленты новостей, LLM API, Let's Encrypt |

Порты, опубликованные Docker, обходят ufw и iptables хоста. Поэтому в prod-конфиге порты сняты у всех сервисов, кроме Caddy: Postgres и go-api не видны снаружи даже при выключенном файрволе.

## Первый запуск

```bash
git clone https://github.com/uselesska/alpha_pokemons.git && cd alpha_pokemons
cp .env.example .env && chmod 600 .env
```

Поменять в `.env`:

| Переменная | Значение на сервере |
|---|---|
| `COMPOSE_FILE` | раскомментировать `docker-compose.yml:deploy/docker-compose.prod.yml` — дальше все команды `docker compose` берут prod-конфиг сами |
| `SITE_ADDRESS` | домен, у которого A-запись указывает на IP сервера → HTTPS; без домена — `:80` (HTTP по IP) |
| `API_MOCKS` | `false` — в `.env.example` стоит `true` для разработки |
| `POSTGRES_PASSWORD` | свой, без символов `@ : / ?`. Задать до первого запуска: Postgres берёт пароль только при создании volume |
| `DEMO_AUTH_PASSWORD` | свой, 12+ символов — пароль тестовых учёток для жюри |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL_*` | ключ команды и модели из списка кейса |

Данные организаторов в git не лежат. Скопировать три CSV в `data/raw/` (иначе загрузится синтетика), PDF аналитики — в `data/alfa-research/`:

```bash
# с машины разработчика
scp data/raw/*.csv user@server:alpha_pokemons/data/raw/
```

Запуск и тестовые учётки:

```bash
docker compose up -d --build --wait
docker compose run --rm seed -demo-users
curl -s https://<домен>/api/health      # {"status":"ok"}; без домена — http://<IP>/api/health
```

Сертификат Caddy получает сам при старте; для этого A-запись уже должна смотреть на сервер, а порт 80 или 443 — быть открыт. Сертификаты лежат в volume `caddy_data`: не удаляйте его, иначе упрётесь в лимиты Let's Encrypt.

## Выкатить новую версию

```bash
cd alpha_pokemons
git rev-parse HEAD > ~/radar-prev-release                     # на что откатываться
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > ~/radar-$(date +%F-%H%M).dump
git fetch --tags origin && git checkout <тег или коммит>      # например v1.0 или origin/main
docker compose up -d --build --wait                           # миграции применяет сервис migrate
curl -s https://<домен>/api/health
```

`--wait` завершается ошибкой, если какой-то сервис не прошёл healthcheck. Причину смотреть в `docker compose ps` и логах ниже.

## Откатиться

1. Если новая версия добавила миграции, откатить их, пока checkout ещё на новом коде: down-файлы есть только в нём. `N` — число новых миграций:

   ```bash
   set -a; . ./.env; set +a
   docker compose run --rm migrate -path=/migrations \
     -database="postgres://$POSTGRES_USER:$POSTGRES_PASSWORD@postgres:5432/$POSTGRES_DB?sslmode=disable" down N
   ```

2. Вернуть код и пересобрать:

   ```bash
   git checkout "$(cat ~/radar-prev-release)"
   docker compose up -d --build --wait
   ```

3. Если испорчены данные — восстановить дамп, сделанный перед выкаткой:

   ```bash
   docker compose stop go-api ingest py-ai
   docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < ~/radar-<дата>.dump
   docker compose up -d --wait
   ```

## Логи и состояние

```bash
docker compose ps                                   # статус и healthcheck каждого сервиса
docker compose logs -f --tail=100 go-api            # то же для ingest, py-ai, caddy
docker compose logs caddy | grep -iE 'certificate|acme'   # выпуск сертификата
docker compose exec postgres psql -U radar -c "SELECT at, kind, action, status, http_status, user_id, details FROM audit_events ORDER BY id DESC LIMIT 20"
docker compose exec postgres psql -U radar -c "SELECT id, last_success_at, consecutive_failures, last_error FROM ingest_sources ORDER BY id"
```

Логи контейнеров ротируются: до 3 файлов по 10 МБ на сервис. Postgres снаружи недоступен; для psql или DBeaver — `docker compose exec` или SSH-туннель к контейнеру.

## Что меняет prod-конфиг

| Что | Зачем |
|---|---|
| Порты сняты у `postgres`, `go-api`, `web`; наружу только `caddy` 80/443 | одна точка входа, файрвол не обходится через Docker |
| `/api/*` → go-api без префикса, всё остальное → web | фронт и API на одном origin, CORS не нужен; фронт ходит в API по `/api` |
| SSE `/api/insights/{id}/ask` без буферизации, закрытая вкладка отменяет запрос | шаги агента видны сразу, прогон не продолжается впустую |
| Относительный `Location` из go-api получает префикс `/api` | ссылка на статус `POST /admin/analyses` работает через прокси |
| `API_MOCKS=false` по умолчанию, `AUTH_DEMO_TOKENS=false` без возможности переопределить | на сервере карточки агента и только вход по паролю |
| Лимиты памяти: postgres 1 ГБ, py-ai 1 ГБ, go-api и ingest по 512 МБ, caddy 256 МБ, web 128 МБ | один сервис не уронит слабый сервер целиком |
| Ротация логов, `restart: unless-stopped`, healthcheck у Caddy | сервер переживает перезагрузку и не забивает диск |

## Ограничения сейчас

- py-ai ещё не пишет карточки: при `API_MOCKS=false` лента пустая. Для показа интерфейса можно временно поставить `API_MOCKS=true`, тогда лента и профиль — помеченные демо-фикстуры, а вход остаётся настоящим.
- Сервис `web` — заглушка, пока фронт не собран в образ. Собранный фронт должен ходить в API по относительному `/api` (`VITE_API_BASE_URL=/api`).
- Образы собираются прямо на сервере, реестра образов нет: откат — пересборка предыдущего коммита.
