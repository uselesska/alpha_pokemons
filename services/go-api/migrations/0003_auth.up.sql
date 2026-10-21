CREATE TABLE users (
    id text PRIMARY KEY,
    login text NOT NULL UNIQUE CHECK (length(login) BETWEEN 1 AND 128),
    password_hash text NOT NULL,
    access_role text NOT NULL CHECK (access_role IN ('company_user', 'admin')),
    -- Справочник companies целиком перезагружается cmd/seed через TRUNCATE.
    -- Учётки живут независимо; демо-компании также могут существовать только в фикстурах.
    company_id text CHECK (company_id ~ '^U_[0-9]+$'),
    business_role text CHECK (business_role IN ('owner', 'ceo', 'cfo', 'chief_accountant', 'treasurer')),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK (
        (access_role = 'company_user' AND company_id IS NOT NULL AND business_role IS NOT NULL)
        OR (access_role = 'admin' AND company_id IS NULL AND business_role IS NULL)
    )
);

CREATE TABLE auth_sessions (
    token_hash text PRIMARY KEY CHECK (token_hash ~ '^[a-f0-9]{64}$'),
    user_id text NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX auth_sessions_user_id_idx ON auth_sessions (user_id);
CREATE INDEX auth_sessions_expires_at_idx ON auth_sessions (expires_at);
