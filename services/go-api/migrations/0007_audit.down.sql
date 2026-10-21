ALTER TABLE agent_trace_steps DROP COLUMN IF EXISTS summary;
DROP INDEX IF EXISTS agent_traces_request_id_idx;
DROP INDEX IF EXISTS agent_traces_user_started_idx;
COMMENT ON COLUMN agent_traces.plan IS NULL;
ALTER TABLE agent_traces
    DROP CONSTRAINT IF EXISTS agent_traces_plan_is_array,
    DROP COLUMN IF EXISTS request_id,
    DROP COLUMN IF EXISTS user_id;
DROP TABLE IF EXISTS audit_events;
