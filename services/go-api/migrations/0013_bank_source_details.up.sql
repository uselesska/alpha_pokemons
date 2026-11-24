ALTER TABLE research_documents ADD COLUMN url text CHECK (url ~ '^https?://[^[:space:]]+$');

-- Add catalog metadata to stored cards from older versions at read time.
CREATE FUNCTION card_with_bank_sources(document jsonb) RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN sources IS NULL THEN document ELSE jsonb_set(document, '{sources}', sources) END
    FROM (
        SELECT jsonb_agg(
            CASE WHEN d.id IS NULL THEN src.source ELSE src.source || jsonb_build_object(
                'title', CASE WHEN src.source ? 'bank_document' THEN src.source->>'title' ELSE d.title END,
                'url', coalesce(d.url, src.source->>'url'),
                'bank_document', coalesce(src.source->'bank_document', jsonb_build_object(
                    'id', d.id, 'date', d.published, 'page', ref.parts[2]::int
                ))
            ) END ORDER BY src.ordinal
        ) AS sources
        FROM jsonb_array_elements(document->'sources') WITH ORDINALITY AS src(source, ordinal)
        LEFT JOIN LATERAL (
            SELECT regexp_match(src.source->>'id', '^alfa:([a-z0-9_]+)#p([1-9][0-9]{0,8})$') AS parts
        ) ref ON src.source->>'type' = 'alfa'
        LEFT JOIN research_documents d ON d.id = ref.parts[1] AND ref.parts[2]::int <= d.pages
    ) enriched
$$;
