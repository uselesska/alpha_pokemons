-- Данные о компаниях из CSV кейса (или синтетика в том же формате): юрлица, связи с физлицами, платежи.
-- Грузит cmd/seed. Колонки повторяют поля CSV в нижнем регистре; производные поля помечены комментарием.
-- Внешних ключей между таблицами нет намеренно: 72% рёбер платежей и 63% связей физлиц ведут к компаниям,
-- которых нет в таблице юрлиц (data/raw/README.md).

CREATE TABLE companies (
    synthetic_u                    text PRIMARY KEY CHECK (synthetic_u ~ '^U_[0-9]+$'),
    org_type                       text,
    okfs_name                      text,
    company_age_years_gradation    text,
    eco_mark_label                 text,
    mainokved_code                 text,
    mainokved_name                 text,
    okved_class                    text,  -- производное: класс ОКВЭД, 2 цифры («46»)
    okved_subclass                 text,  -- производное: подкласс, «46.9»; NULL, если код короче
    okved_group                    text,  -- производное: группа, 4 цифры, «46.90»; NULL, если код короче
    negativemark                   boolean,
    amount_workers_fns_gradation   text,
    amount_workers_spark_gradation text,
    cl_type                        text,
    cl_product_rko_mark            boolean,
    cl_product_gar_mark            boolean,
    cl_product_loa_mark            boolean,
    cl_product_lea_mark            boolean,
    cl_product_dep_mark            boolean,
    cl_product_zpp_mark            boolean,
    fts_flag                       boolean,
    fts_countries                  text[] NOT NULL DEFAULT '{}',  -- производное из FTS_COUNTRY_NAME: «ОАЭ, ИНДИЯ» → {ОАЭ,ИНДИЯ}
    factoring_mark                 boolean,
    revenue_company                numeric(20, 2) CHECK (revenue_company >= 0),  -- рубли в год
    group_id                       text,
    city                           text,
    region                         text
);

CREATE INDEX companies_group_id_idx ON companies (group_id);

-- Связи физлиц с компаниями. Сырые идентификаторы физлиц в LLM не уходят — только агрегаты связей.
CREATE TABLE company_person_links (
    synthetic_f text NOT NULL CHECK (synthetic_f ~ '^F_[0-9]+$'),
    synthetic_u text NOT NULL CHECK (synthetic_u ~ '^U_[0-9]+$'),
    city_name   text,
    rc_name     text,  -- федеральный округ проживания
    PRIMARY KEY (synthetic_f, synthetic_u)
);

CREATE INDEX company_person_links_synthetic_u_idx ON company_person_links (synthetic_u);

-- Граф платежей: одна строка на пару «плательщик → получатель», повторы пар из CSV просуммированы.
-- Платежи самой себе не хранятся. Первичный ключ (payer, beneficiary) служит и индексом по payer.
CREATE TABLE payments (
    payer       text NOT NULL CHECK (payer ~ '^U_[0-9]+$'),
    beneficiary text NOT NULL CHECK (beneficiary ~ '^U_[0-9]+$'),
    pay_amt     numeric(20, 2) NOT NULL CHECK (pay_amt >= 0),  -- рубли
    pay_cnt     bigint CHECK (pay_cnt >= 0),
    source_rows integer NOT NULL DEFAULT 1,  -- сколько строк CSV слито в эту пару
    PRIMARY KEY (payer, beneficiary),
    CHECK (payer <> beneficiary)
);

CREATE INDEX payments_beneficiary_idx ON payments (beneficiary);

-- Журнал загрузок: по sha256 файлов cmd/seed понимает, что данные уже загружены, и не грузит их повторно.
CREATE TABLE data_load_runs (
    id             bigserial PRIMARY KEY,
    dataset        text NOT NULL,                -- raw | synthetic
    status         text NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    loader_version integer NOT NULL,
    files          jsonb NOT NULL,               -- имя файла → sha256
    stats          jsonb,                        -- отчёт: строки, отбраковка, исправления по колонкам
    error          text,
    started_at     timestamptz NOT NULL DEFAULT now(),
    finished_at    timestamptz
);

-- Отбракованные строки (не больше 1000 на файл за загрузку) — чтобы разбирать кривые данные без исходного CSV.
CREATE TABLE data_load_rejects (
    run_id bigint NOT NULL REFERENCES data_load_runs (id) ON DELETE CASCADE,
    file   text NOT NULL,
    line   integer NOT NULL,
    reason text NOT NULL,
    raw    text
);

CREATE INDEX data_load_rejects_run_id_idx ON data_load_rejects (run_id);
