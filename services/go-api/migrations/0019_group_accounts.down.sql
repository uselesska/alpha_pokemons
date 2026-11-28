BEGIN;
-- Require explicit deprovisioning. Rolling the schema back must not delete accounts.
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM users WHERE access_role='group_user') THEN
        RAISE EXCEPTION 'deprovision group users before rolling back group access';
    END IF;
END $$;
DROP TABLE group_account_companies;
DROP TABLE group_accounts;
-- Keep the expanded audit role vocabulary so historical group requests stay intact.
ALTER TABLE users DROP CONSTRAINT users_access_role_check, DROP CONSTRAINT users_check;
ALTER TABLE users ADD CONSTRAINT users_access_role_check CHECK (access_role IN ('company_user','admin'));
ALTER TABLE users ADD CONSTRAINT users_check CHECK (
    (access_role='company_user' AND company_id IS NOT NULL AND business_role IS NOT NULL) OR
    (access_role='admin' AND company_id IS NULL AND business_role IS NULL)
);
COMMIT;
