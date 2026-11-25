DROP VIEW current_insights;
DROP INDEX insights_rank_feed_idx, insights_date_feed_idx;
DROP TRIGGER insights_rank_from_card ON insights;
DROP FUNCTION insights_set_rank_score();
ALTER TABLE insights DROP COLUMN rank_score;
DROP FUNCTION card_rank_score(jsonb);
DROP FUNCTION feed_freshness(timestamptz, date);

CREATE VIEW current_insights AS
SELECT i.* FROM insights i
LEFT JOIN news n ON n.url=i.card#>>'{sources,0,url}'
WHERE NOT coalesce(n.is_duplicate,false) AND (
    i.news_version_id IS NULL OR EXISTS (
        SELECT 1 FROM news_input_heads h WHERE h.version_id=i.news_version_id
    )
);
