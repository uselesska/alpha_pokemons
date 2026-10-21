-- Таблицы под py-ai: разметка новостей, аналитика Альфа-Банка (чанки с эмбеддингами pgvector), трассы агента
-- и карточки инсайтов. Пишет py-ai, go-api читает карточки для /feed и /insights. Схему ведёт go-api
-- (migrations/README.md): новая колонка или таблица для py-ai — запрос Бэкенду 1 и новая миграция.
--
-- Эмбеддинги — vector без размерности: модель (EMBEDDINGS_MODEL) ещё не выбрана. Модель пишется рядом с вектором,
-- сравнивать можно только векторы одной модели (WHERE embedding_model = ...). Точный поиск по тысячам строк —
-- миллисекунды; когда модель зафиксируем, миграция задаст размерность и HNSW-индекс.

-- Разметка новости (py-ai/enrichment) — одна строка на новость; в очереди обогащения только первые новости
-- кластеров, перепечатки берут разметку первой новости своего кластера.
CREATE TABLE news_annotations (
    news_id         text PRIMARY KEY REFERENCES news (id) ON DELETE CASCADE,
    schema_version  text NOT NULL,                  -- версия contracts/schemas/news-enriched
    event_type      text NOT NULL CHECK (event_type ~ '^[a-z][a-z0-9_]*$'),  -- key_rate, commodity_prices…; как Insight.event.event_type
    okved_classes   text[] NOT NULL DEFAULT '{}',   -- затронутые отрасли: классы ОКВЭД из 2 цифр, как companies.okved_class
    regions         text[] NOT NULL DEFAULT '{}',   -- как companies.region
    countries       text[] NOT NULL DEFAULT '{}',   -- как companies.fts_countries (верхний регистр)
    commodities     text[] NOT NULL DEFAULT '{}',
    macro_factors   text[] NOT NULL DEFAULT '{}',   -- словарь из ml/feature-map
    severity        real CHECK (severity BETWEEN 0 AND 1),  -- сила события для скора ранжирования
    summary         text,
    facts           jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(facts) = 'array'),  -- факты, участники, сроки, числа
    payload         jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),             -- разметка целиком, как вернула модель после валидации
    model           text NOT NULL,                  -- какая LLM размечала
    prompt_version  text,
    embedding       vector,
    embedding_model text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now(),
    CHECK ((embedding IS NULL) = (embedding_model IS NULL))
);

CREATE INDEX news_annotations_event_type_idx ON news_annotations (event_type);
CREATE INDEX news_annotations_okved_classes_idx ON news_annotations USING gin (okved_classes);
CREATE INDEX news_annotations_regions_idx ON news_annotations USING gin (regions);
CREATE INDEX news_annotations_countries_idx ON news_annotations USING gin (countries);
CREATE INDEX news_annotations_commodities_idx ON news_annotations USING gin (commodities);
CREATE INDEX news_annotations_macro_factors_idx ON news_annotations USING gin (macro_factors);

-- Материалы ЦМИ Альфа-Банка из data/alfa-research/catalog.json (PDF в git не лежат: запрет на распространение).
CREATE TABLE research_documents (
    id        text PRIMARY KEY CHECK (id ~ '^[a-z0-9_]+$'),  -- id из catalog.json; в карточке alfa:<id>#p<страница>
    file      text NOT NULL,
    title     text NOT NULL,
    series    text,
    published text NOT NULL CHECK (published ~ '^[0-9]{4}-[0-9]{2}(-[0-9]{2})?$'),  -- как в каталоге: день бывает неизвестен
    pages     integer NOT NULL CHECK (pages >= 1),
    stale     boolean NOT NULL DEFAULT false,  -- устарел: показываем, но не выдаём за текущую позицию банка (Source.stale)
    topics    text[] NOT NULL DEFAULT '{}',
    sha256    text CHECK (sha256 ~ '^[0-9a-f]{64}$'),  -- PDF, из которого нарезаны чанки: изменился — перенарезать
    loaded_at timestamptz NOT NULL DEFAULT now()
);

-- Фрагменты материалов для search_alfa_research: на странице может быть несколько чанков (текст, таблица, график).
-- source_ref совпадает с source_id утверждения карточки — alfa:<документ>#p<страница>.
CREATE TABLE research_chunks (
    document_id     text NOT NULL REFERENCES research_documents (id) ON DELETE CASCADE,
    page            integer NOT NULL CHECK (page >= 1),
    chunk_no        integer NOT NULL CHECK (chunk_no >= 0),
    source_ref      text NOT NULL GENERATED ALWAYS AS ('alfa:' || document_id || '#p' || page::text) STORED,
    content_type    text NOT NULL DEFAULT 'text' CHECK (content_type IN ('text', 'table', 'chart')),
    section         text,
    content         text NOT NULL CHECK (content <> ''),
    extractor       text NOT NULL,  -- откуда текст: tesseract (scripts/data/ocr_research.py), qwen3-vl для таблиц и графиков
    token_count     integer CHECK (token_count >= 0),
    embedding       vector,
    embedding_model text,
    -- Полнотекстовый поиск рядом с векторным: числа и термины («14%», «ОФЗ») эмбеддинги ловят хуже.
    tsv             tsvector NOT NULL GENERATED ALWAYS AS (to_tsvector('russian', coalesce(section, '') || ' ' || content)) STORED,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (document_id, page, chunk_no),
    CHECK ((embedding IS NULL) = (embedding_model IS NULL))
);

CREATE INDEX research_chunks_source_ref_idx ON research_chunks (source_ref);
CREATE INDEX research_chunks_tsv_idx ON research_chunks USING gin (tsv);

-- Трасса агента (критерий 12): по trace_id карточки восстанавливаются план, вызовы инструментов и LLM, замечания
-- критика, использованные источники и признаки компании. Формат шагов — contracts/schemas/trace (план).
CREATE TABLE agent_traces (
    id                text PRIMARY KEY CHECK (id ~ '^tr_[A-Za-z0-9_-]+$'),
    purpose           text NOT NULL CHECK (purpose IN ('feed', 'analysis', 'chat')),  -- предрасчёт ленты, проверка админа, вопрос по карточке
    company_id        text CHECK (company_id ~ '^U_[0-9]+$'),
    role              text CHECK (role IN ('owner', 'ceo', 'cfo', 'chief_accountant', 'treasurer')),
    news_id           text REFERENCES news (id) ON DELETE SET NULL,
    analysis_id       text REFERENCES admin_analyses (id) ON DELETE SET NULL,
    insight_id        text,  -- карточка-результат; без FK: трасса начинается раньше, чем появляется карточка
    status            text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'completed', 'failed')),
    outcome           text CHECK (outcome IN ('relevant', 'not_relevant', 'insufficient_data')),
    plan              jsonb,
    steps_count       integer NOT NULL DEFAULT 0 CHECK (steps_count >= 0),
    critic_iterations integer NOT NULL DEFAULT 0 CHECK (critic_iterations >= 0),
    prompt_tokens     integer NOT NULL DEFAULT 0 CHECK (prompt_tokens >= 0),
    completion_tokens integer NOT NULL DEFAULT 0 CHECK (completion_tokens >= 0),
    cost_rub          numeric(12, 4) NOT NULL DEFAULT 0 CHECK (cost_rub >= 0),  -- для дневного бюджета LLM_DAILY_BUDGET_RUB
    error             text,
    started_at        timestamptz NOT NULL DEFAULT now(),
    finished_at       timestamptz,
    CHECK ((status = 'running') = (finished_at IS NULL)),
    CHECK (outcome IS NULL OR status = 'completed')
);

CREATE INDEX agent_traces_company_idx ON agent_traces (company_id, started_at DESC);
CREATE INDEX agent_traces_started_at_idx ON agent_traces (started_at);

-- Шаги трассы по порядку. input/output — усечённые аргументы и результаты (без сырых id физлиц и секретов).
CREATE TABLE agent_trace_steps (
    trace_id          text NOT NULL REFERENCES agent_traces (id) ON DELETE CASCADE,
    seq               integer NOT NULL CHECK (seq >= 1),
    stage             text NOT NULL CHECK (stage IN ('plan', 'tool', 'llm', 'draft', 'critic', 'revise', 'final')),
    name              text NOT NULL,  -- инструмент (search_alfa_research), задача LLM или стадия
    status            text NOT NULL CHECK (status IN ('ok', 'error', 'skipped')),
    input             jsonb,
    output            jsonb,          -- у critic — замечания
    source_ids        text[] NOT NULL DEFAULT '{}',  -- источники, которые шаг нашёл или использовал: news:…, alfa:…#p…
    feature_refs      text[] NOT NULL DEFAULT '{}',  -- признаки компании, на которые опирался шаг
    model             text,
    prompt_tokens     integer CHECK (prompt_tokens >= 0),
    completion_tokens integer CHECK (completion_tokens >= 0),
    cost_rub          numeric(12, 4) CHECK (cost_rub >= 0),
    duration_ms       integer CHECK (duration_ms >= 0),
    error             text,
    started_at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (trace_id, seq)
);

-- Карточки инсайтов, предрасчитанные агентом: одна на «событие × компания × роль». card — карточка целиком
-- по contracts/schemas/insight.schema.json, go-api отдаёт её как есть. Колонки для ленты триггер заполняет
-- из card: писать их не нужно, разойтись с карточкой они не могут.
-- Пишет py-ai: сначала agent_traces (trace_id карточки — FK), затем
--   INSERT INTO insights (id, company_id, role, cluster_id, news_id, card) VALUES (...)
--   ON CONFLICT (cluster_id, company_id, role) WHERE cluster_id IS NOT NULL
--   DO UPDATE SET card = EXCLUDED.card, news_id = EXCLUDED.news_id;
-- Пересчёт того же события заменяет карточку, а не добавляет вторую в ленту. id карточки — детерминированный
-- (например, ins_<компания>_<кластер>_<роль>): ссылка на карточку переживает пересчёт.
CREATE TABLE insights (
    id                 text PRIMARY KEY CHECK (id ~ '^ins_[A-Za-z0-9_-]+$'),
    company_id         text NOT NULL CHECK (company_id ~ '^U_[0-9]+$'),
    role               text NOT NULL CHECK (role IN ('owner', 'ceo', 'cfo', 'chief_accountant', 'treasurer')),
    cluster_id         bigint REFERENCES event_clusters (id) ON DELETE SET NULL,  -- событие из ингеста; NULL — новость не из лент
    news_id            text REFERENCES news (id) ON DELETE SET NULL,             -- новость, по которой строилась карточка
    card               jsonb NOT NULL CHECK (jsonb_typeof(card) = 'object'),
    status             text NOT NULL DEFAULT 'published' CHECK (status IN ('published', 'hidden')),  -- hidden — снята с ленты (жалоба, ошибка)
    -- Из card (триггер insights_from_card):
    schema_version     text NOT NULL,
    trace_id           text NOT NULL REFERENCES agent_traces (id),
    impact_direction   text NOT NULL CHECK (impact_direction IN ('risk', 'opportunity', 'mixed', 'neutral')),
    impact_score       double precision NOT NULL CHECK (impact_score BETWEEN 0 AND 1),
    event_published_at timestamptz NOT NULL,
    created_at         timestamptz NOT NULL,
    updated_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (card ->> 'id' = id AND card ->> 'company_id' = company_id AND card ->> 'role' = role)
);

CREATE UNIQUE INDEX insights_event_idx ON insights (cluster_id, company_id, role) WHERE cluster_id IS NOT NULL;
-- GET /feed: компания и роль из сессии, по убыванию impact.score, затем по дате события; курсор — по этим же колонкам.
CREATE INDEX insights_feed_idx ON insights (company_id, role, impact_score DESC, event_published_at DESC, id) WHERE status = 'published';
CREATE INDEX insights_trace_id_idx ON insights (trace_id);

CREATE FUNCTION insights_from_card() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.schema_version     := NEW.card ->> 'schema_version';
    NEW.trace_id           := NEW.card ->> 'trace_id';
    NEW.impact_direction   := NEW.card #>> '{impact,direction}';
    NEW.impact_score       := (NEW.card #>> '{impact,score}')::double precision;
    NEW.event_published_at := (NEW.card #>> '{event,published_at}')::timestamptz;
    NEW.created_at         := (NEW.card ->> 'created_at')::timestamptz;
    NEW.updated_at         := now();
    RETURN NEW;
END
$$;

CREATE TRIGGER insights_from_card BEFORE INSERT OR UPDATE OF card ON insights
    FOR EACH ROW EXECUTE FUNCTION insights_from_card();
