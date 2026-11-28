-- Archived cards can be signed. Keep the estimate separate from the reviewed JSON.
ALTER TABLE insights ADD COLUMN legacy_impact jsonb;

CREATE FUNCTION card_with_legacy_impact(document jsonb, estimate jsonb)
RETURNS jsonb LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE WHEN estimate IS NULL
        OR document #>> '{impact,level}' IS DISTINCT FROM 'unknown'
        OR document #>> '{relevance,assessment,impact_status}' IS DISTINCT FROM 'not_assessed'
        THEN document
        ELSE jsonb_set(jsonb_set(document, '{impact}', (document->'impact') || estimate),
                       '{relevance,assessment,impact_status}', '"qualitative_exposure_v1"')
    END
$$;

CREATE OR REPLACE FUNCTION insights_from_card() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.card IS DISTINCT FROM OLD.card THEN
        NEW.legacy_impact := NULL;
    END IF;
    NEW.schema_version     := NEW.card ->> 'schema_version';
    NEW.trace_id           := NEW.card ->> 'trace_id';
    NEW.impact_direction   := NEW.card #>> '{impact,direction}';
    NEW.impact_score       := CASE
        WHEN (NEW.card #>> '{impact,level}' = 'unknown' OR
              NEW.card #>> '{relevance,assessment,impact_status}' = 'qualitative_exposure_v1')
         AND NEW.card #>> '{relevance,assessment,version}' = 'evidence-relevance/2'
        THEN (NEW.card #>> '{relevance,score}')::double precision
        WHEN NEW.card #>> '{relevance,assessment,impact_status}' = 'qualitative_exposure_v1'
        THEN 0
        ELSE (NEW.card #>> '{impact,score}')::double precision
    END;
    NEW.event_published_at := (NEW.card #>> '{event,published_at}')::timestamptz;
    NEW.created_at         := (NEW.card ->> 'created_at')::timestamptz;
    NEW.updated_at         := now();
    RETURN NEW;
END
$$;

CREATE OR REPLACE VIEW current_insights AS
SELECT i.id, i.company_id, i.role, i.cluster_id, i.news_id,
       card_with_legacy_impact(i.card, i.legacy_impact) AS card,
       i.status, i.schema_version, i.trace_id, i.impact_direction, i.impact_score,
       i.event_published_at, i.created_at, i.updated_at, i.news_version_id
FROM insights i
LEFT JOIN news n ON n.url=i.card#>>'{sources,0,url}'
WHERE NOT coalesce(n.is_duplicate,false) AND (
    i.news_version_id IS NULL OR EXISTS (
        SELECT 1 FROM news_input_heads h WHERE h.version_id=i.news_version_id
    )
);

UPDATE insights SET card = card
WHERE card #>> '{relevance,assessment,impact_status}' = 'qualitative_exposure_v1';
