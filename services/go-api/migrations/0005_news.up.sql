-- Новости из ингеста (cmd/ingest): источники и состояние их обхода, кластеры событий, новости, очередь обогащения.
-- Пишет go-api; py-ai читает новости и забирает задачи из enrichment_jobs (разметка — news_annotations, 0006).

-- Источники из config/sources.yaml и состояние обхода (internal/ingest/scheduler). Источник, убранный из конфига,
-- не удаляется, а выключается: на него ссылаются сохранённые новости.
CREATE TABLE ingest_sources (
    id                   text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9_]{0,63}$'),
    name                 text NOT NULL,
    publisher            text NOT NULL,  -- издание: в карточке инсайта — Source.publisher
    kind                 text NOT NULL CHECK (kind IN ('regulator', 'media')),
    url                  text NOT NULL,
    lang                 text CHECK (lang IN ('ru', 'en')),
    enabled              boolean NOT NULL DEFAULT true,
    last_attempt_at      timestamptz,
    last_success_at      timestamptz,    -- последний обход без ошибки, в том числе «лента не изменилась» (304)
    next_run_at          timestamptz,    -- NULL — обойти сразу после старта
    consecutive_failures integer NOT NULL DEFAULT 0 CHECK (consecutive_failures >= 0),
    last_error           text,
    last_http_status     integer,
    etag                 text,           -- условный GET: лента не изменилась — 304 без тела
    last_modified        text,
    last_items           integer,        -- записей в ленте при последнем удачном обходе с телом
    last_new             integer,        -- из них новых
    total_new            bigint NOT NULL DEFAULT 0,
    updated_at           timestamptz NOT NULL DEFAULT now()
);

-- Кластер события: перепечатки одного материала — тот же канонический URL или simhash ближе порога в окне 72 ч
-- (internal/ingest/dedup). Ранжирование штрафует повторы (novelty) по news_count и sources_count,
-- карточка показывает все источники кластера. Пересказ своими словами simhash не ловит — это эмбеддинги py-ai.
CREATE TABLE event_clusters (
    id                 bigserial PRIMARY KEY,
    title              text NOT NULL,  -- заголовок первой новости
    first_published_at timestamptz NOT NULL,
    last_published_at  timestamptz NOT NULL,
    news_count         integer NOT NULL DEFAULT 1 CHECK (news_count >= 1),
    sources_count      integer NOT NULL DEFAULT 1 CHECK (sources_count >= 1),
    created_at         timestamptz NOT NULL DEFAULT now(),
    updated_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (first_published_at <= last_published_at)
);

CREATE INDEX event_clusters_last_published_at_idx ON event_clusters (last_published_at DESC);

-- Новость после нормализации (internal/ingest/normalize). id стабилен между машинами и пересборками БД:
-- <источник>_<первые 12 hex sha256 канонической ссылки> — на него ссылаются eval-разметка и снапшот новостей.
-- В карточке инсайта новость — источник news:<id>.
CREATE TABLE news (
    id             text PRIMARY KEY CHECK (id ~ '^[a-z][a-z0-9_]*_[0-9a-f]{12}$'),
    source_id      text NOT NULL REFERENCES ingest_sources (id),
    guid           text,                        -- id записи в ленте, если был
    url            text NOT NULL UNIQUE,        -- канонический: без utm-меток, якоря и порта по умолчанию
    title          text NOT NULL CHECK (title <> ''),
    body           text NOT NULL,               -- текст или лид без разметки, абзацы через \n; пусто — в ленте был только заголовок
    lang           text CHECK (lang IN ('ru', 'en')),
    author         text,
    categories     text[] NOT NULL DEFAULT '{}',
    published_at   timestamptz NOT NULL,
    date_guessed   boolean NOT NULL DEFAULT false,  -- даты в ленте не было или она кривая: стоит время обхода
    fetched_at     timestamptz NOT NULL DEFAULT now(),
    simhash        bigint NOT NULL,             -- 64-битный отпечаток заголовка и текста (dedup.Simhash), биты как есть
    cluster_id     bigint NOT NULL REFERENCES event_clusters (id),
    is_duplicate   boolean NOT NULL,            -- не первая новость кластера: перепечатка
    dedup_distance integer CHECK (dedup_distance BETWEEN 0 AND 64),  -- бит до ближайшей новости кластера; NULL у первой
    CHECK (is_duplicate = (dedup_distance IS NOT NULL))
);

CREATE INDEX news_cluster_id_idx ON news (cluster_id);
CREATE INDEX news_published_at_idx ON news (published_at DESC);
CREATE INDEX news_source_id_idx ON news (source_id, published_at DESC);

-- Очередь обогащения для py-ai (разметка, факты, эмбеддинг → news_annotations).
-- Ингест ставит задачу в одной транзакции с новостью и шлёт NOTIFY news_enrichment с id новости: воркер может
-- слушать канал (LISTEN news_enrichment) вместо частого опроса. В очередь попадает только первая новость кластера —
-- перепечатки не тратят дневной бюджет LLM. Регулятор (ЦБ) — priority 10, СМИ — 0.
--
-- Как воркеру py-ai взять задачу (несколько воркеров не возьмут одну и ту же):
--   UPDATE enrichment_jobs SET status = 'running', attempts = attempts + 1, started_at = now(),
--          lease_expires_at = now() + interval '5 minutes'
--   WHERE news_id = (SELECT news_id FROM enrichment_jobs WHERE status = 'queued' AND available_at <= now()
--                    ORDER BY priority DESC, enqueued_at, news_id FOR UPDATE SKIP LOCKED LIMIT 1)
--   RETURNING news_id;
-- Готово: status = 'done', finished_at = now(), lease_expires_at = NULL.
-- Временная ошибка: status = 'queued', available_at = now() + бэкофф, lease_expires_at = NULL, last_error;
-- исчерпаны попытки — status = 'failed', finished_at = now(). Истёкший lease (воркер упал) — обратно в 'queued'.
CREATE TABLE enrichment_jobs (
    news_id          text PRIMARY KEY REFERENCES news (id) ON DELETE CASCADE,
    status           text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    priority         smallint NOT NULL DEFAULT 0,  -- больше — раньше
    attempts         integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    enqueued_at      timestamptz NOT NULL DEFAULT now(),
    available_at     timestamptz NOT NULL DEFAULT now(),  -- не раньше: бэкофф после ошибки
    started_at       timestamptz,
    finished_at      timestamptz,
    lease_expires_at timestamptz,
    last_error       text,
    CHECK ((status = 'running') = (lease_expires_at IS NOT NULL)),
    CHECK ((status IN ('done', 'failed')) = (finished_at IS NOT NULL))
);

CREATE INDEX enrichment_jobs_queued_idx ON enrichment_jobs (priority DESC, enqueued_at, news_id) WHERE status = 'queued';
CREATE INDEX enrichment_jobs_running_idx ON enrichment_jobs (lease_expires_at) WHERE status = 'running';
