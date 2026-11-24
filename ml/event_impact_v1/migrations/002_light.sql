-- Stage 2 is additive and owns no corpus or product data.
DO $$ BEGIN
 IF current_database() <> 'radar_ml_dev' THEN RAISE EXCEPTION 'refusing non-dev database'; END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS event_impact;
CREATE TABLE IF NOT EXISTS event_impact.light_authorizations (
 authorization_id text PRIMARY KEY,
 policy_hash text NOT NULL,
 policy jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS event_impact.light_requests (
 request_key text PRIMARY KEY,
 execution_mode text NOT NULL CHECK(execution_mode IN ('fixture_replay','live')),
 authorization_id text REFERENCES event_impact.light_authorizations(authorization_id),
 request jsonb NOT NULL,
 response jsonb,
 response_hash text,
 status text NOT NULL CHECK(status IN ('reserved','complete','unknown_spent')),
 reserved_rub numeric(18,6) NOT NULL DEFAULT 0 CHECK(reserved_rub>=0),
 reserved_until timestamptz,
 usage jsonb,
 created_at timestamptz NOT NULL DEFAULT now(),
 finished_at timestamptz
);
CREATE TABLE IF NOT EXISTS event_impact.light_results (
 artifact_id text PRIMARY KEY,
 event_id text NOT NULL,
 event_version integer NOT NULL,
 input_fingerprint text NOT NULL,
 request_key text NOT NULL,
 status text NOT NULL,
 result jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS event_impact.combined_results (
 artifact_id text PRIMARY KEY,
 event_id text NOT NULL,
 event_version integer NOT NULL,
 rules_artifact_id text NOT NULL,
 light_artifact_id text NOT NULL,
 result jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
