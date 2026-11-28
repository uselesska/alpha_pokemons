BEGIN;
ALTER TABLE users DROP CONSTRAINT users_access_role_check, DROP CONSTRAINT users_check;
ALTER TABLE users ADD CONSTRAINT users_access_role_check CHECK (access_role IN ('company_user','admin','group_user'));
ALTER TABLE users ADD CONSTRAINT users_check CHECK (
    (access_role='company_user' AND company_id IS NOT NULL AND business_role IS NOT NULL) OR
    (access_role='admin' AND company_id IS NULL AND business_role IS NULL) OR
    (access_role='group_user' AND company_id IS NULL AND business_role IS NOT NULL)
);
ALTER TABLE audit_events DROP CONSTRAINT audit_events_access_role_check;
ALTER TABLE audit_events ADD CONSTRAINT audit_events_access_role_check CHECK (access_role IN ('company_user','admin','group_user'));

CREATE TABLE group_accounts (
    user_id text PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    group_id text NOT NULL CHECK (group_id <> ''),
    label text NOT NULL CHECK (label <> '')
);

-- companies is periodically reloaded. Validate current membership when reading.
CREATE TABLE group_account_companies (
    user_id text NOT NULL REFERENCES group_accounts(user_id) ON DELETE CASCADE,
    company_id text NOT NULL CHECK (company_id ~ '^U_[0-9]+$'),
    PRIMARY KEY (user_id, company_id)
);
COMMIT;
