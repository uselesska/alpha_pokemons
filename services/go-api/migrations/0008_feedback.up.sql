-- Оценки карточек пользователями «полезно / нет» (критерий 8): PUT /insights/{id}/feedback (internal/feedback).
-- Одна оценка на пользователя и карточку, повторная заменяет её. insight_id без FK: при API_MOCKS=true
-- оценивают фикстуры, которых нет в insights, — такие оценки помечены data_source = 'demo_fixture'.
-- Компания, роль и trace_id запоминаются на момент оценки: метрика считается по срезам и связывается
-- с прогоном агента (модель, промпт), даже если карточку потом пересчитали.
CREATE TABLE insight_feedback (
    user_id     text NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    insight_id  text NOT NULL CHECK (insight_id ~ '^ins_[A-Za-z0-9_-]+$'),
    company_id  text NOT NULL CHECK (company_id ~ '^U_[0-9]+$'),
    role        text NOT NULL CHECK (role IN ('owner', 'ceo', 'cfo', 'chief_accountant', 'treasurer')),
    trace_id    text,  -- agent_traces.id карточки; без FK, как в audit_events
    data_source text NOT NULL CHECK (data_source IN ('agent', 'demo_fixture')),
    rating      text NOT NULL CHECK (rating IN ('useful', 'not_useful')),
    -- Причины — только у «не полезно»; справочник — FeedbackReason в contracts/openapi/public-api.yaml.
    reasons     text[] NOT NULL DEFAULT '{}' CHECK (
        reasons <@ ARRAY['not_relevant', 'inaccurate', 'obvious', 'no_action', 'other']::text[]
        AND (rating = 'not_useful' OR cardinality(reasons) = 0)
    ),
    comment     text CHECK (length(comment) BETWEEN 1 AND 1000),  -- недоверенный текст пользователя
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, insight_id)
);

CREATE INDEX insight_feedback_insight_idx ON insight_feedback (insight_id);
CREATE INDEX insight_feedback_updated_at_idx ON insight_feedback (updated_at);
