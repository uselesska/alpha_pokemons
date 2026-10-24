ALTER TABLE news
    ADD COLUMN resolved_url text,
    ADD COLUMN text_origin text NOT NULL DEFAULT 'unknown' CHECK (text_origin IN ('unknown','article','feed_content','feed_summary','title_only')),
    ADD COLUMN fetch_error text,
    ADD COLUMN content_hash text CHECK (content_hash ~ '^[a-f0-9]{64}$');
CREATE INDEX news_resolved_url_idx ON news(resolved_url) WHERE resolved_url IS NOT NULL;
-- Old rows remain unknown until the full-text parser verifies their origin.
