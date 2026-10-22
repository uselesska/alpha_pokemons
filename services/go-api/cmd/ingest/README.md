# cmd/ingest — воркер сбора новостей

По расписанию обходит источники из [`config/sources.yaml`](../../config/sources.yaml), сохраняет новости и кластеры событий в Postgres и ставит новые события на обогащение в py-ai. Логика — в [`internal/ingest`](../../internal/ingest/README.md); в docker compose — сервис `ingest`.

```bash
# из services/go-api
go run ./cmd/ingest            # по расписанию: INGEST_INTERVAL или interval источника
go run ./cmd/ingest -once      # один обход всех включённых источников и выход (ошибка — если не удалось ни одного)
go run ./cmd/ingest -dry-run   # без БД: что пришло из каждой ленты и сколько записей прошло нормализацию
go run ./cmd/ingest -sources path/to/sources.yaml -dry-run   # проверить другой список
go run ./cmd/ingest -export ../../data/news-snapshot -days 30  # резервный снапшот из БД (заголовок, анонс, ссылка)
go run ./cmd/ingest -import ../../data/news-snapshot           # загрузить снапшот в БД и выйти
```

Если в БД нет ни одной новости, а `INGEST_SNAPSHOT_DIR` задан (в compose — `data/news-snapshot`), при старте ингест сам загружает снапшот и дальше обходит ленты. Подробнее — [data/news-snapshot](../../../../data/news-snapshot/README.md).

| Переменная | По умолчанию | Что задаёт |
|---|---|---|
| `DATABASE_URL` | — | Postgres; для `-dry-run` не нужна |
| `INGEST_INTERVAL` | `15m` | интервал обхода источников без своего `interval` (от 1m до 24h) |
| `INGEST_SOURCES_FILE` | `config/sources.yaml` | список источников; в Docker — `/app/config/sources.yaml` |
| `INGEST_SNAPSHOT_DIR` | пусто | резервный снапшот для пустой БД; в Docker — `/app/snapshot` |

Что происходит за один обход источника:

1. Загрузка ленты условным GET (ETag / Last-Modified из прошлого ответа): лента не изменилась — 304, разбирать нечего.
2. Обрыв сети, таймаут, 408/429/5xx, обрезанная лента — до 3 попыток с паузой 2 с → 4 с (±25%, `Retry-After` сервера важнее, не больше 30 с). 4xx и HTML вместо ленты не повторяются.
3. Записи → нормализация → дедуп → сохранение: каждая новость — своей транзакцией вместе с кластером и задачей в `enrichment_jobs` (+ `NOTIFY news_enrichment`).
4. Итог пишется в `ingest_sources`: успех — следующий обход через интервал; сбой — `consecutive_failures + 1` и отсрочка interval·2^(n−1), не больше 6 часов. ETag запоминается только после сохранения записей.

Параллельно — не больше 4 лент; разбор лент идёт параллельно, дедуп и запись — по очереди. При остановке (SIGTERM) начатые обходы дожидаются, прерванный обход не считается сбоем источника. После перезапуска индекс дедупа прогревается новостями последних 4 суток из БД.

Состояние источников:

```sql
SELECT id, enabled, last_success_at, next_run_at, consecutive_failures, last_error, last_items, last_new, total_new
FROM ingest_sources ORDER BY id;
```
