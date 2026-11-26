-- Карточки с индексом evidence-relevance/2 (event-discovery/4) сортируются в ленте по
-- индексу релевантности, пока сила влияния не оценена (impact.level = 'unknown').
-- У прежних карточек impact.score = 0, поэтому они остаются ниже новых и идут по дате.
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

UPDATE insights SET card = card
WHERE card #>> '{relevance,assessment,version}' = 'evidence-relevance/2';
