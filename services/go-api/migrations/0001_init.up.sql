-- Базовая миграция: включаем pgvector. Таблицы — следующими миграциями (см. docs/data-model).
CREATE EXTENSION IF NOT EXISTS vector;
