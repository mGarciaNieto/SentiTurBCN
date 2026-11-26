-- Defines the schema and tables for storing the results of the sentiment analysis pipeline
CREATE SCHEMA IF NOT EXISTS indicators;

CREATE TABLE IF NOT EXISTS indicators.pipeline_run (
    run_id          integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    created_at      timestamptz NOT NULL DEFAULT now(),
    review_count    integer NOT NULL CHECK (review_count >= 0),
    sentiment_model text NOT NULL,
    embedding_model text NOT NULL
);

-- One row per data source processed in a run
CREATE TABLE IF NOT EXISTS indicators.run_source (
    run_id              integer NOT NULL
        REFERENCES indicators.pipeline_run ON DELETE CASCADE,
    data_source         text NOT NULL,
    source_capture_date date,
    review_count        integer NOT NULL CHECK (review_count >= 0),
    PRIMARY KEY (run_id, data_source)
);

CREATE TABLE IF NOT EXISTS indicators.topic (
    run_id     integer NOT NULL REFERENCES indicators.pipeline_run ON DELETE CASCADE,
    topic_id   integer NOT NULL,
    label      text NOT NULL,
    keywords   text[] NOT NULL DEFAULT '{}',
    is_outlier boolean NOT NULL DEFAULT false,
    PRIMARY KEY (run_id, topic_id)
);

-- One row per run, month, source, district, establishment type and subtype,
-- language and topic. Missing values are stored as 'unknown', never NULL
-- Establishment values are not constrained here so new sources need no DDL
-- The allowed vocabulary is in docs/contracte_indicadors.md
CREATE TABLE IF NOT EXISTS indicators.review_counts (
    run_id                integer NOT NULL,
    period_month          date NOT NULL CHECK (extract(day FROM period_month) = 1),
    data_source           text NOT NULL,
    district              text NOT NULL,
    establishment_type    text NOT NULL,
    establishment_subtype text NOT NULL,
    language              text NOT NULL CHECK (language IN ('en', 'es', 'ca')),
    topic_id              integer NOT NULL,
    review_count          integer NOT NULL CHECK (review_count > 0),
    positive_count        integer NOT NULL CHECK (positive_count >= 0),
    neutral_count         integer NOT NULL CHECK (neutral_count >= 0),
    negative_count        integer NOT NULL CHECK (negative_count >= 0),
    PRIMARY KEY (
        run_id, period_month, data_source, district,
        establishment_type, establishment_subtype, language, topic_id
    ),
    FOREIGN KEY (run_id, data_source)
        REFERENCES indicators.run_source ON DELETE CASCADE,
    FOREIGN KEY (run_id, topic_id) REFERENCES indicators.topic ON DELETE CASCADE,
    CHECK (positive_count + neutral_count + negative_count = review_count)
);

CREATE OR REPLACE VIEW indicators.latest_run AS
SELECT *
FROM indicators.pipeline_run
ORDER BY created_at DESC, run_id DESC
LIMIT 1;
