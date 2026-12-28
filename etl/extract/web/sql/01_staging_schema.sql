-- =============================================================
-- 1. STAGING LAYER: Hasil Mentah Web Scraping HTML (Wikipedia)
-- =============================================================
CREATE SCHEMA IF NOT EXISTS staging;

CREATE TABLE IF NOT EXISTS staging.wiki_movies_raw (
    id                  BIGSERIAL PRIMARY KEY,
    run_id              VARCHAR(64) NOT NULL,
    wiki_url            TEXT NOT NULL,
    imdb_id             VARCHAR(20),               -- Join key ke TMDB/OMDb API (jika ada di External links)
    rank_position       INTEGER,
    title               TEXT NOT NULL,
    release_year        INTEGER,
    worldwide_gross_usd BIGINT,
    budget_raw          TEXT,
    runtime_minutes     INTEGER,
    directors           JSONB DEFAULT '[]'::jsonb,
    top_actors          JSONB DEFAULT '[]'::jsonb,
    countries           JSONB DEFAULT '[]'::jsonb,
    languages           JSONB DEFAULT '[]'::jsonb,
    extract_method      VARCHAR(32) NOT NULL,      -- 'bs4_wikitable+infobox'
    scraped_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (run_id, wiki_url)
);

CREATE INDEX IF NOT EXISTS idx_wiki_movies_raw_imdb_id
    ON staging.wiki_movies_raw (imdb_id);

CREATE INDEX IF NOT EXISTS idx_wiki_movies_raw_title_year
    ON staging.wiki_movies_raw (title, release_year);

-- Tabel pencatatan metrik ingestion (untuk Poin Penilaian #3)
CREATE TABLE IF NOT EXISTS staging.ingestion_metrics (
    run_id              VARCHAR(64) PRIMARY KEY,
    source_name         VARCHAR(64) NOT NULL,      -- misal: 'wikipedia_html_bs4'
    started_at          TIMESTAMPTZ NOT NULL,
    finished_at         TIMESTAMPTZ NOT NULL,
    total_duration_sec  NUMERIC(10, 3) NOT NULL,
    total_requests      INTEGER NOT NULL,
    success_count       INTEGER NOT NULL,
    failure_count       INTEGER NOT NULL,
    success_rate_pct    NUMERIC(5, 2) NOT NULL,
    avg_latency_ms      NUMERIC(10, 2) NOT NULL,
    p95_latency_ms      NUMERIC(10, 2) NOT NULL,
    max_latency_ms      NUMERIC(10, 2) NOT NULL,
    throughput_rps      NUMERIC(10, 3) NOT NULL,
    total_html_bytes    BIGINT NOT NULL,
    completeness_pct    NUMERIC(5, 2) NOT NULL,
    status_breakdown    JSONB DEFAULT '{}'::jsonb
);
