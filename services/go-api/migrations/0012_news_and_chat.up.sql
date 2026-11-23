CREATE TABLE chat_turns (
    id bigserial PRIMARY KEY, user_id text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    company_id text NOT NULL, role text NOT NULL, insight_id text NOT NULL REFERENCES insights(id) ON DELETE CASCADE,
    question text NOT NULL, answer text NOT NULL
);
CREATE INDEX chat_turns_context_idx ON chat_turns(user_id,company_id,role,insight_id,id DESC);

CREATE TABLE news_input_heads (
    source_news_id text PRIMARY KEY, version_id bigint NOT NULL REFERENCES news_input_versions(id)
);
CREATE UNIQUE INDEX news_input_head_version_idx ON news_input_heads(version_id);
INSERT INTO news_input_heads
SELECT DISTINCT ON (source_news_id) source_news_id,id FROM news_input_versions ORDER BY source_news_id,id DESC;

ALTER TABLE insights ADD COLUMN news_version_id bigint REFERENCES news_input_versions(id);
DO $$ BEGIN
    IF to_regclass('ml_candidate_reviews') IS NOT NULL THEN
        UPDATE insights i SET news_version_id=j.news_input_version_id
        FROM ml_candidate_reviews r JOIN insight_candidates c ON c.id=r.candidate_id
        JOIN recommendation_jobs j ON j.id=c.job_id WHERE i.id=r.insight_id;
    END IF;
END $$;

CREATE FUNCTION track_news_input() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO news_input_heads VALUES (NEW.source_news_id,NEW.id)
    ON CONFLICT(source_news_id) DO UPDATE SET version_id=excluded.version_id
    WHERE news_input_heads.version_id < excluded.version_id;
    RETURN NEW;
END $$;
CREATE TRIGGER track_news_input AFTER INSERT ON news_input_versions
FOR EACH ROW EXECUTE FUNCTION track_news_input();

ALTER TABLE recommendation_jobs ADD COLUMN from_correction boolean NOT NULL DEFAULT false;

-- Re-evaluate the company/role contexts already analysed for this publication.
CREATE FUNCTION refresh_news_contexts() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.version_id = OLD.version_id THEN RETURN NEW; END IF;
    IF EXISTS (SELECT 1 FROM news WHERE id=NEW.source_news_id AND is_duplicate) THEN RETURN NEW; END IF;

    -- Imported demo cards may have a source URL but no recommendation job or version.
    UPDATE insights i SET news_version_id=OLD.version_id
    FROM news_input_versions v
    WHERE v.id=OLD.version_id AND i.news_version_id IS NULL AND i.status='published'
      AND i.card#>>'{sources,0,url}'=v.payload->>'url';

    INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version,max_attempts,from_correction)
    SELECT DISTINCT ON (j.company_id,j.role)
        NEW.version_id,j.company_profile_version_id,j.company_id,j.role,'fulltext-role-alfa/2',j.max_attempts,true
    FROM recommendation_jobs j WHERE j.news_input_version_id=OLD.version_id
    ORDER BY j.company_id,j.role,j.company_profile_version_id DESC,j.id DESC
    ON CONFLICT DO NOTHING;

    INSERT INTO recommendation_jobs(news_input_version_id,company_profile_version_id,company_id,role,pipeline_version,from_correction)
    SELECT DISTINCT NEW.version_id,p.id,i.company_id,i.role,'fulltext-role-alfa/2',true
    FROM insights i JOIN LATERAL (
        SELECT id FROM company_profile_versions WHERE company_id=i.company_id AND schema_version='1.0' ORDER BY id DESC LIMIT 1
    ) p ON true
    WHERE i.news_version_id=OLD.version_id AND i.status='published'
      AND NOT EXISTS (SELECT 1 FROM recommendation_jobs j WHERE j.news_input_version_id=NEW.version_id
        AND j.company_id=i.company_id AND j.role=i.role AND j.pipeline_version='fulltext-role-alfa/2')
    ON CONFLICT DO NOTHING;
    RETURN NEW;
END $$;
CREATE TRIGGER refresh_news_contexts AFTER UPDATE ON news_input_heads
FOR EACH ROW EXECUTE FUNCTION refresh_news_contexts();

CREATE VIEW current_news_inputs AS
SELECT v.* FROM news_input_heads h JOIN news_input_versions v ON v.id=h.version_id
LEFT JOIN news n ON n.id=h.source_news_id WHERE NOT coalesce(n.is_duplicate,false);

-- Keep the immutable reviewed JSON. Add links to other publications only when reading.
CREATE FUNCTION card_with_reprints(document jsonb) RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN links IS NULL THEN document ELSE
        jsonb_set(document,'{sources}',(document->'sources') || links) END
    FROM (
        SELECT jsonb_agg(jsonb_build_object(
            'id','news:' || copy.id,'type','news','title',copy.title,'publisher',s.publisher,
            'url',copy.url,'published_at',to_char(copy.published_at AT TIME ZONE 'UTC','YYYY-MM-DD"T"HH24:MI:SS"Z"'),
            'excerpt',NULL,'stale',false) ORDER BY copy.published_at,copy.id) AS links
        FROM news original JOIN news copy ON copy.cluster_id=original.cluster_id AND copy.id<>original.id
        JOIN ingest_sources s ON s.id=copy.source_id
        WHERE original.url=document#>>'{sources,0,url}'
        AND NOT EXISTS (SELECT 1 FROM jsonb_array_elements(document->'sources') src
                        WHERE src->>'id'='news:' || copy.id)
    ) copies
$$;

CREATE VIEW current_insights AS
SELECT i.* FROM insights i
LEFT JOIN news n ON n.url=i.card#>>'{sources,0,url}'
WHERE NOT coalesce(n.is_duplicate,false) AND (
    i.news_version_id IS NULL OR EXISTS (
        SELECT 1 FROM news_input_heads h WHERE h.version_id=i.news_version_id
    )
);
