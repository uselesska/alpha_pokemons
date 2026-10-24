BEGIN;
-- Preserve the old ML candidate contract; body evidence and required role use v2.
DO $$
DECLARE old_name text;
BEGIN
    FOR old_name IN
        SELECT conname FROM pg_constraint
        WHERE conrelid='insight_candidates'::regclass AND contype='c'
          AND pg_get_constraintdef(oid) LIKE '%insight-candidate/1%'
    LOOP
        EXECUTE format('ALTER TABLE insight_candidates DROP CONSTRAINT %I', old_name);
    END LOOP;
END $$;
ALTER TABLE insight_candidates ADD CONSTRAINT insight_candidates_schema_version
    CHECK (coalesce(payload->>'schema_version','') IN ('insight-candidate/1','insight-candidate/2'));
ALTER TABLE insight_candidates ADD CONSTRAINT insight_candidates_v2_role
    CHECK (payload->>'schema_version' <> 'insight-candidate/2' OR
           coalesce(payload->>'role','') IN ('owner','ceo','cfo','chief_accountant','treasurer'));
COMMIT;
