-- Opt-in, additive downstream storage. Never alters corpus or product tables.
DO $$ BEGIN
 IF current_database() <> 'radar_ml_dev' THEN RAISE EXCEPTION 'refusing non-dev database'; END IF;
END $$;
CREATE SCHEMA IF NOT EXISTS event_impact;
CREATE TABLE IF NOT EXISTS event_impact.discovery_results (
 artifact_id text PRIMARY KEY,
 event_id text NOT NULL,
 event_version integer NOT NULL CHECK(event_version>0),
 rules_version text NOT NULL,
 rules_fingerprint text NOT NULL,
 input_fingerprint text NOT NULL,
 status text NOT NULL CHECK(status IN ('hypotheses_ready','no_rule_match','needs_review')),
 result jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(event_id,event_version,rules_version,rules_fingerprint,input_fingerprint)
);
CREATE INDEX IF NOT EXISTS discovery_by_event ON event_impact.discovery_results(event_id,event_version);
