BEGIN;
-- Intentionally refuses rollback while v2 data exists instead of silently deleting it.
ALTER TABLE insight_candidates DROP CONSTRAINT insight_candidates_v2_role;
ALTER TABLE insight_candidates DROP CONSTRAINT insight_candidates_schema_version;
ALTER TABLE insight_candidates ADD CONSTRAINT insight_candidates_schema_version
    CHECK (payload->>'schema_version' IS NOT DISTINCT FROM 'insight-candidate/1');
COMMIT;
