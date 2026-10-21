-- Журнал аудита (internal/audit) и учёт токенов пользователя по трассам агента (internal/quota).

-- Аудит: кто, что и когда делал — HTTP-запросы к API, вызовы py-ai, инструментов агента и LLM.
-- go-api пишет http_request и ai_call (source = 'go-api'), py-ai — tool_call и llm_call (source = 'py-ai').
-- В журнал не попадают тела запросов, пароли, токены, тексты вопросов и сырые id физлиц: только факт обращения,
-- его цель, итог и расход. Связка с остальным — request_id (заголовок X-Request-Id) и trace_id.
CREATE TABLE audit_events (
    id                bigserial PRIMARY KEY,
    at                timestamptz NOT NULL DEFAULT now(),
    source            text NOT NULL CHECK (source IN ('go-api', 'py-ai')),
    kind              text NOT NULL CHECK (kind IN ('http_request', 'ai_call', 'tool_call', 'llm_call')),
    request_id        text,          -- X-Request-Id: связывает запрос, вызов py-ai и трассу
    trace_id          text,          -- agent_traces.id; без FK — аудит пишется независимо от трассы
    user_id           text,          -- users.id; NULL — без сессии или фоновый прогон
    company_id        text CHECK (company_id ~ '^U_[0-9]+$'),
    access_role       text CHECK (access_role IN ('company_user', 'admin')),
    action            text NOT NULL, -- «GET /feed», «POST /agent/chat», имя инструмента, задача LLM
    target            text,          -- insight_id, analysis_id, news_id …
    status            text NOT NULL CHECK (status IN ('ok', 'error', 'denied')),  -- denied — 401/403/429: отказ по правам или лимиту
    http_status       integer,
    duration_ms       integer CHECK (duration_ms >= 0),
    model             text,
    prompt_tokens     integer CHECK (prompt_tokens >= 0),
    completion_tokens integer CHECK (completion_tokens >= 0),
    cost_rub          numeric(12, 4) CHECK (cost_rub >= 0),
    details           jsonb CHECK (details IS NULL OR jsonb_typeof(details) = 'object')  -- код ошибки, исход, усечённые аргументы инструмента
);

CREATE INDEX audit_events_at_idx ON audit_events (at);
CREATE INDEX audit_events_user_idx ON audit_events (user_id, at DESC) WHERE user_id IS NOT NULL;
CREATE INDEX audit_events_request_idx ON audit_events (request_id) WHERE request_id IS NOT NULL;
CREATE INDEX audit_events_trace_idx ON audit_events (trace_id) WHERE trace_id IS NOT NULL;

-- Прогон агента по запросу пользователя: py-ai пишет user_id и request_id из запроса go-api.
-- Сумма prompt_tokens + completion_tokens по user_id за сутки по Москве — квота USER_DAILY_TOKEN_LIMIT.
-- Фоновый предрасчёт ленты — user_id NULL, в квоту пользователей не входит.
ALTER TABLE agent_traces
    ADD COLUMN user_id text,
    ADD COLUMN request_id text,
    ADD CONSTRAINT agent_traces_plan_is_array CHECK (plan IS NULL OR jsonb_typeof(plan) = 'array');

COMMENT ON COLUMN agent_traces.plan IS 'План агента: JSON-массив строк — шаги человеческим языком (GET /insights/{id}/trace → plan)';

CREATE INDEX agent_traces_user_started_idx ON agent_traces (user_id, started_at) WHERE user_id IS NOT NULL;
CREATE INDEX agent_traces_request_id_idx ON agent_traces (request_id) WHERE request_id IS NOT NULL;

-- Итог шага для человека: его отдаёт GET /insights/{id}/trace и событие step в потоке /ask.
-- input/output остаются в БД для разбора и наружу не отдаются.
ALTER TABLE agent_trace_steps ADD COLUMN summary text CHECK (length(summary) <= 500);
