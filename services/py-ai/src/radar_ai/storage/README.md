# storage — БД

Чтение и запись в Postgres: новости и разметка, чанки аналитики, профили, инсайты, трассы. Векторный поиск через pgvector. Схему не меняет — миграции ведёт go-api.

`recommendations.py` реализует общую с Go очередь 0008: claim с lease и фильтром pipeline_version, renew, транзакционный finish/candidate и ограниченный fail/retry. Источник схемы — только Go migrations.
