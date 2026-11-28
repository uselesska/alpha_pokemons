-- Срочные расчёты (проверка новости из админки) обрабатывает отдельная полоса ML-воркера,
-- параллельно основной очереди: основная берёт priority=0, срочная — priority>0.
ALTER TABLE recommendation_jobs ADD COLUMN priority smallint NOT NULL DEFAULT 0 CHECK (priority >= 0);
CREATE INDEX recommendation_jobs_priority_queued_idx ON recommendation_jobs (available_at,id)
    WHERE status='queued' AND priority>0;
