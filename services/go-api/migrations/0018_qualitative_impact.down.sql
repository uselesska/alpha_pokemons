CREATE OR REPLACE VIEW current_insights AS
SELECT i.id, i.company_id, i.role, i.cluster_id, i.news_id, i.card, i.status,
       i.schema_version, i.trace_id, i.impact_direction, i.impact_score,
       i.event_published_at, i.created_at, i.updated_at, i.news_version_id FROM insights i
LEFT JOIN news n ON n.url=i.card#>>'{sources,0,url}'
WHERE NOT coalesce(n.is_duplicate,false) AND (
    i.news_version_id IS NULL OR EXISTS (
        SELECT 1 FROM news_input_heads h WHERE h.version_id=i.news_version_id
    )
);

CREATE OR REPLACE FUNCTION insights_from_card() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.schema_version     := NEW.card ->> 'schema_version';
    NEW.trace_id           := NEW.card ->> 'trace_id';
    NEW.impact_direction   := NEW.card #>> '{impact,direction}';
    NEW.impact_score       := CASE
        WHEN NEW.card #>> '{impact,level}' = 'unknown'
         AND NEW.card #>> '{relevance,assessment,version}' = 'evidence-relevance/2'
        THEN (NEW.card #>> '{relevance,score}')::double precision
        ELSE (NEW.card #>> '{impact,score}')::double precision
    END;
    NEW.event_published_at := (NEW.card #>> '{event,published_at}')::timestamptz;
    NEW.created_at         := (NEW.card ->> 'created_at')::timestamptz;
    NEW.updated_at         := now();
    RETURN NEW;
END
$$;

DROP FUNCTION card_with_legacy_impact(jsonb, jsonb);
ALTER TABLE insights DROP COLUMN legacy_impact;

UPDATE insights SET card = card
WHERE card #>> '{relevance,assessment,impact_status}' = 'qualitative_exposure_v1';
