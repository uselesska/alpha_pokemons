CREATE TABLE admin_analyses (
    id text PRIMARY KEY,
    requested_by text NOT NULL,
    company_id text NOT NULL CHECK (company_id ~ '^U_[0-9]+$'),
    business_role text NOT NULL CHECK (business_role IN ('owner', 'ceo', 'cfo', 'chief_accountant', 'treasurer')),
    input jsonb NOT NULL,
    profile jsonb NOT NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    result jsonb,
    error jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    lease_expires_at timestamptz,
    CHECK (
        (status = 'queued' AND result IS NULL AND error IS NULL AND started_at IS NULL AND finished_at IS NULL AND lease_expires_at IS NULL)
        OR (status = 'running' AND result IS NULL AND error IS NULL AND started_at IS NOT NULL AND finished_at IS NULL AND lease_expires_at IS NOT NULL)
        OR (status = 'completed' AND result IS NOT NULL AND error IS NULL AND finished_at IS NOT NULL AND lease_expires_at IS NULL)
        OR (status = 'failed' AND result IS NULL AND error IS NOT NULL AND finished_at IS NOT NULL AND lease_expires_at IS NULL)
    )
);
CREATE INDEX admin_analyses_queued_idx ON admin_analyses (created_at, id) WHERE status = 'queued';
CREATE INDEX admin_analyses_running_idx ON admin_analyses (lease_expires_at) WHERE status = 'running';
