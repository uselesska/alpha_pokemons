# P02 local runtime — SQLite → PostgreSQL

Ветка `codex/runtime-integration-p02` зависит от локального P01 commit `92210bf`; P01 не слит в origin/main. По уточнению пользователя от 2026-10-23 первый рабочий вариант использует SQLite в папке проекта. Это локальный worker/CLI, не запущенный HTTP-сервис и не полноценный production deployment.

## Быстрый запуск из корня репозитория

```powershell
ml/.scratch/venv/Scripts/python.exe -m ml.runtime_v1 --env-file ml/runtime_v1/.env.example --init --demo
ml/.scratch/venv/Scripts/python.exe -m ml.runtime_v1 --env-file ml/runtime_v1/.env.example
```

Первый запуск создаёт `ml/.scratch/runtime-v1/runtime.sqlite3`, сохраняет одну настоящую новость из committed snapshot и существующий saved extraction (не baseline), обрабатывает её для исходной компании `U_102920`. Результат: `done`, один candidate. Следующий процесс: `idle`, дублей нет. В локальном seed cluster_id=1 — **явно демонстрационный**, а не заявленный реальный Go cluster; publication ID сохранён без изменения. На PostgreSQL cluster_id читается из `news`, без синтеза.

SQLite и saved events лежат в ignored `ml/.scratch/`, не коммитятся. Для реального сохранённого события поместить ровно один bare NewsEvent или annotation envelope в `<ML_EVENTS>/<news_id>.jsonl`, сохранить исходную новость в news и поставить existing enrichment_jobs. `ML_PROFILES` указывает существующие 115 ML profiles, `ML_COMPANY_IDS` — выбранные исходные IDs через запятую. Неизвестная компания — ошибка, без fallback. `--max-jobs N` обрабатывает до N готовых заданий; на ошибке останавливается с exit=1. Для polling использовать внешний scheduler, новый daemon framework не добавлен.

Env-файл — копия `.env.example`, поддерживает только четыре указанных параметра, без shell expansion; уже заданные переменные процесса имеют приоритет. В общий root .env ничего не дописывается, секреты не выводятся.

## Общий путь для двух БД

`Store(DATABASE_URL)` → `claim` existing enrichment_jobs → SELECT news → explicit `snapshot` adapter → existing `read_events` → existing `rank` → existing `to_annotation` → atomic annotation + candidates + job done.

- Схема, scoring и extractor ML Core не изменены. Нет LLM, HTTP-клиента, автоматического baseline или генерации Insight.
- `news.body` нормализуется и сокращается по Go `snapshot.Lead` (включая byte-index правило границы предложения), затем проверяется NewsSnapshot. Go может вернуть501 символ с многоточием на длинном неразрывном тексте; ML max500 тогда отказывает, не ослабляет schema. Текст за пределами lead не становится evidence. `source_id`, URL, published_at, date_guessed, categories и настоящий cluster сохраняются.
- Saved event должен соответствовать публикации по schema/quotes/source refs/URL/date_guessed. Противоречащий envelope или несколько events → permanent invalid_input. Один файл на публикацию позволяет избежать загрузки всего корпуса на каждую job.
- `insight_candidates` хранит news/company/cluster, полный payload, provenance, processing, matcher_version, input SHA256, review_required, timestamps и last_error. Точные profile/news/event/cluster/matcher образуют отдельный hash для каждой компании: добавление другой компании не дублирует первую. Новые версии входов могут создавать новые versions, это история, не дубль неизменной обработки.
- Никаких INSERT/UPDATE в `insights`. Локальная пустая insights table служит только isolation assertion; полноценный Go /feed на SQLite не работает. Проверка настоящего HTTP /feed в этом окружении не выполнена.
- При конфликте annotation сохраняются существующие severity/embedding/embedding_model; extractor adapter их не генерирует. Политика переэмбеддинга при изменении event остаётся Back-2.
- Ошибки хранятся в `enrichment_jobs.last_error`, без raw provider text/secrets. Успешный candidate.last_error=NULL; при отказе candidate не создаётся. insufficient_data → done, annotation сохранена, candidates=0. No match → done, candidates=0, не утверждение об отсутствии риска.

## Очередь и восстановление

SQLite claim сериализован `BEGIN IMMEDIATE`; PostgreSQL использует `FOR UPDATE SKIP LOCKED`. Работа с ML проходит вне claim-транзакции. Finish берёт job lock и проверяет attempts token + непросроченный lease: старый worker после reclaim не пишет. Annotation, все выбранные candidates и done фиксируются одной транзакцией. Ошибка внутри finish откатывает их целиком.

Lease300сек, три попытки; временная storage error возвращает queued с backoff30сек, затем failed. Истёкшие running jobs reclaim, но после трёх попыток terminal failed/retry_limit. Необработанный crash оставляет running до expiry, затем восстанавливается. Если сама БД недоступна и failure-state записать нельзя, гарантируется rollback либо recovery через lease, не немедленный queued. Новая платная попытка невозможна: extractor вообще не импортируется.

SQLite OperationalError классифицируется как временная с максимум3 попытками (включает не только busy, но и некоторые ошибки конфигурации). Источники/профили предполагаются неизменяемыми во время job, как в текущем ingest; для обновляемых news потребуется version fencing источника. SQLite serializes writes и предназначен для локального прототипа, не многопользовательского production.

## Переключение PostgreSQL

После однократной подготовки БД меняется только `DATABASE_URL=postgresql://...` в локальном env. Worker/ML код тот же. Драйвер `psycopg[binary]` уже указан в services/py-ai/pyproject.toml; использовать окружение с зависимостями py-ai. SQLite файл автоматически в PostgreSQL не переносится: там нужны исходные news/jobs с настоящими cluster IDs и те же company profiles/events.

Предпосылки: backend migrations0001–0007 уже применены; затем Back-1 должен проверить и включить `candidates.sql` в свою следующую миграцию. Этот SQL совместим с SQLite/PostgreSQL (JSONB и timestamps в PostgreSQL, SQLite хранит JSON text); drop для отката — `DROP TABLE insight_candidates`. CLI `--init/--demo` **запрещены на PostgreSQL**, backend schema автоматически не создаётся и новости не подменяются demo данными. Обычный запуск после подготовки: та же команда без --init/--demo. `candidates.sql` пока предложение, согласование от имени Back-1 не заявлено; пользователь согласовал локальный SQLite вариант.

PostgreSQL smoke включён в `test_postgres.py`: отдельная временная схема, реальные backend migrations, candidate create/drop/create, news→annotation→candidate, повтор и отсутствие published Insight. Требует TEST_DATABASE_URL на тестовой БД с pgvector в public и правами CREATE SCHEMA. Без URL явно SKIP. Production DB не использовать.

## P03

Нужны runtime packaging/deployment с включением ML, проверенный PostgreSQL/Go /feed smoke, реальные source/bank materials, роль ЛПР, отдельный draft contract, semantic evaluation и review gate. Не превращать relevance0–100 в impact/confidence; не заполнять alfa_view выдуманным материалом. P03 не реализован.

Проверки и review: VERIFICATION.md.
