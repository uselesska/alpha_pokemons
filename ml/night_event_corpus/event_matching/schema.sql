-- Additive storage for explicitly approved Event Corpus matches.
DO $$ BEGIN
 IF current_database() NOT IN ('radar_ml_dev', 'radar') THEN RAISE EXCEPTION 'wrong database'; END IF;
END $$;

CREATE TABLE IF NOT EXISTS night_event_corpus.event_match_applications (
 seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 application_id text NOT NULL UNIQUE,
 report_id text NOT NULL,
 group_id text NOT NULL,
 canonical_event_id text NOT NULL REFERENCES night_event_corpus.events(id),
 policy_version text NOT NULL,
 proposal jsonb NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 rolled_back_at timestamptz,
 UNIQUE (report_id, group_id)
);

CREATE TABLE IF NOT EXISTS night_event_corpus.event_match_members (
 application_id text NOT NULL REFERENCES night_event_corpus.event_match_applications(application_id),
 canonical_event_id text NOT NULL REFERENCES night_event_corpus.events(id),
 event_id text NOT NULL,
 event_version integer NOT NULL,
 removed_at timestamptz,
 PRIMARY KEY (application_id, event_id),
 FOREIGN KEY (event_id, event_version) REFERENCES night_event_corpus.event_versions(event_id, version)
);

CREATE UNIQUE INDEX IF NOT EXISTS event_match_one_active_group
 ON night_event_corpus.event_match_members (event_id) WHERE removed_at IS NULL;
CREATE INDEX IF NOT EXISTS event_match_active_group
 ON night_event_corpus.event_match_members (canonical_event_id) WHERE removed_at IS NULL;

CREATE OR REPLACE VIEW night_event_corpus.event_match_sources AS
SELECT m.canonical_event_id, m.event_id, m.event_version, s.news_version_id,
       n.source_news_id AS publication_id,
       NULLIF(regexp_replace(lower(btrim(i.publisher)), '[[:space:]]+', ' ', 'g'), '') AS publisher,
       COALESCE(i.id, n.payload->>'source_id') AS source_id, s.evidence,
       n.payload->>'url' AS source_url, n.payload->>'title' AS source_title
FROM night_event_corpus.event_match_members m
JOIN night_event_corpus.source_refs s ON (s.event_id, s.event_version) = (m.event_id, m.event_version)
JOIN public.news_input_versions n ON n.id=s.news_version_id
LEFT JOIN public.ingest_sources i ON i.id=n.payload->>'source_id'
WHERE m.removed_at IS NULL;

CREATE OR REPLACE VIEW night_event_corpus.event_match_groups AS
SELECT m.canonical_event_id,
       count(DISTINCT m.event_id) AS event_count,
       count(DISTINCT s.publication_id) AS publication_count,
       count(DISTINCT s.publisher) AS publisher_count,
       count(DISTINCT s.publication_id) FILTER (WHERE s.publisher IS NULL) AS unknown_publisher_publications
FROM night_event_corpus.event_match_members m
LEFT JOIN night_event_corpus.event_match_sources s USING (canonical_event_id, event_id, event_version)
WHERE m.removed_at IS NULL
GROUP BY m.canonical_event_id;
