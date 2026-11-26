-- Verify a legacy source excerpt against the manually transcribed material from the
-- same document and page. Preserve the original method when the card recorded it.
CREATE OR REPLACE FUNCTION card_with_bank_sources(document jsonb) RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT CASE WHEN sources IS NULL THEN document ELSE jsonb_set(document, '{sources}', sources) END
    FROM (
        SELECT jsonb_agg(
            CASE WHEN d.id IS NULL THEN src.source ELSE src.source || jsonb_build_object(
                'title', CASE WHEN src.source ? 'bank_document' THEN src.source->>'title' ELSE d.title END,
                'url', coalesce(d.url, src.source->>'url'),
                'bank_document', coalesce(nullif(src.source->'bank_document', 'null'::jsonb), jsonb_build_object(
                    'id', d.id, 'date', d.published, 'page', ref.parts[2]::int
                )) || CASE WHEN src.source#>>'{bank_document,review_method}' IS NULL AND EXISTS (
                    SELECT 1 FROM research_chunks c
                    WHERE c.document_id = d.id AND c.page = ref.parts[2]::int
                      AND c.extractor = 'excerpts.json' AND c.content = src.source->>'excerpt'
                ) THEN '{"review_method":"matched_manual_transcription"}'::jsonb ELSE '{}'::jsonb END
            ) END ORDER BY src.ordinal
        ) AS sources
        FROM jsonb_array_elements(document->'sources') WITH ORDINALITY AS src(source, ordinal)
        LEFT JOIN LATERAL (
            SELECT regexp_match(src.source->>'id', '^alfa:([a-z0-9_]+)#p([1-9][0-9]{0,8})$') AS parts
        ) ref ON src.source->>'type' = 'alfa'
        LEFT JOIN research_documents d ON d.id = ref.parts[1] AND ref.parts[2]::int <= d.pages
    ) enriched
$$;
