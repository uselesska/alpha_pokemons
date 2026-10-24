DROP INDEX news_resolved_url_idx;
ALTER TABLE news DROP COLUMN resolved_url, DROP COLUMN text_origin, DROP COLUMN fetch_error, DROP COLUMN content_hash;
