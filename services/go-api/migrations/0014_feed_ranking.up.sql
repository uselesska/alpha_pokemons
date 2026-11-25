-- Store a stable base score; add bounded freshness at the feed's evaluation date.
CREATE FUNCTION card_rank_score(document jsonb) RETURNS integer
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE WHEN document #>> '{ranking,version}' = 'reading-order/2'
            AND jsonb_typeof(document #> '{ranking,components,company_match}') = 'number'
            AND jsonb_typeof(document #> '{ranking,components,modality}') = 'number'
            AND jsonb_typeof(document #> '{ranking,components,source}') = 'number'
            AND jsonb_typeof(document #> '{ranking,components,company_evidence}') = 'number'
            AND jsonb_typeof(document #> '{ranking,components,role_action}') = 'number'
        THEN least(36, greatest(0, (document #>> '{ranking,components,company_match}')::numeric))::integer
            + least(16, greatest(0, (document #>> '{ranking,components,modality}')::numeric))::integer
            + least(4, greatest(0, (document #>> '{ranking,components,source}')::numeric))::integer
            + least(9, greatest(0, (document #>> '{ranking,components,company_evidence}')::numeric))::integer
            + least(4, greatest(0, (document #>> '{ranking,components,role_action}')::numeric))::integer
        ELSE CASE document #>> '{relevance,assessment,decision}'
                WHEN 'direct' THEN 36 WHEN 'supported_conditional' THEN 24
                ELSE CASE WHEN jsonb_typeof(document #> '{relevance,score}') = 'number'
                    THEN round(24 * least(1, greatest(0, (document #>> '{relevance,score}')::numeric)))::integer
                    ELSE 12 END
            END
            -- Historical cards often lack structured modality and exposure.
            + 6 + 3
            + CASE WHEN document #>> '{sources,0,publisher}' IN ('cbr_press', 'cbr_events')
                    OR document #>> '{sources,0,id}' ~ '^news:cbr_(press|events)_'
                THEN 4 ELSE 0 END
        END
$$;

CREATE FUNCTION feed_freshness(published_at timestamptz, evaluation_day date) RETURNS integer
LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE WHEN age BETWEEN 0 AND 11 THEN 12 - age ELSE 0 END
    FROM (SELECT evaluation_day - (published_at AT TIME ZONE 'UTC')::date AS age) dates
$$;

ALTER TABLE insights ADD COLUMN rank_score integer;
UPDATE insights SET rank_score = card_rank_score(card);
ALTER TABLE insights ALTER COLUMN rank_score SET NOT NULL;

CREATE FUNCTION insights_set_rank_score() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.rank_score := card_rank_score(NEW.card);
    RETURN NEW;
END
$$;

CREATE TRIGGER insights_rank_from_card
    BEFORE INSERT OR UPDATE OF card, rank_score ON insights
    FOR EACH ROW EXECUTE FUNCTION insights_set_rank_score();

CREATE INDEX insights_rank_feed_idx ON insights
    (company_id, role, rank_score DESC, event_published_at DESC, id) WHERE status = 'published';
CREATE INDEX insights_date_feed_idx ON insights
    (company_id, role, event_published_at DESC, id) WHERE status = 'published';

CREATE OR REPLACE VIEW current_insights AS
SELECT i.* FROM insights i
LEFT JOIN news n ON n.url=i.card#>>'{sources,0,url}'
WHERE NOT coalesce(n.is_duplicate,false) AND (
    i.news_version_id IS NULL OR EXISTS (
        SELECT 1 FROM news_input_heads h WHERE h.version_id=i.news_version_id
    )
);
