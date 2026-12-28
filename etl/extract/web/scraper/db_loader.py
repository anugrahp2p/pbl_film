"""Loader PostgreSQL untuk menyimpan hasil scraping Wikipedia dan metrik ingestion."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2.extras import Json, execute_values

from scraper.metrics import RunMetricsSummary


def get_pg_connection():
    """Membuat koneksi PostgreSQL dari environment variables."""
    return psycopg2.connect(
        host=os.getenv("PG_HOST", "localhost"),
        port=int(os.getenv("PG_PORT", "5432")),
        dbname=os.getenv("PG_DATABASE", "movie_dw"),
        user=os.getenv("PG_USER", "postgres"),
        password=os.getenv("PG_PASSWORD", ""),
    )


def ensure_staging_schema(conn, schema_path: Path) -> None:
    """Menjalankan DDL SQL untuk memastikan tabel staging tersedia."""
    ddl_sql = schema_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(ddl_sql)
    conn.commit()


def load_movies_to_staging(conn, records: list[dict[str, Any]]) -> int:
    """Memuat daftar film hasil scraping ke tabel staging.wiki_movies_raw."""
    if not records:
        return 0

    insert_sql = """
        INSERT INTO staging.wiki_movies_raw (
            run_id, wiki_url, imdb_id, rank_position, title, release_year,
            worldwide_gross_usd, budget_raw, runtime_minutes,
            directors, top_actors, countries, languages,
            extract_method, scraped_at
        ) VALUES %s
        ON CONFLICT (run_id, wiki_url) DO UPDATE SET
            imdb_id = EXCLUDED.imdb_id,
            rank_position = EXCLUDED.rank_position,
            title = EXCLUDED.title,
            release_year = EXCLUDED.release_year,
            worldwide_gross_usd = EXCLUDED.worldwide_gross_usd,
            budget_raw = EXCLUDED.budget_raw,
            runtime_minutes = EXCLUDED.runtime_minutes,
            directors = EXCLUDED.directors,
            top_actors = EXCLUDED.top_actors,
            countries = EXCLUDED.countries,
            languages = EXCLUDED.languages,
            extract_method = EXCLUDED.extract_method,
            scraped_at = EXCLUDED.scraped_at;
    """

    rows = [
        (
            rec["run_id"],
            rec["wiki_url"],
            rec.get("imdb_id"),
            rec.get("rank_position"),
            rec["title"],
            rec.get("release_year"),
            rec.get("worldwide_gross_usd"),
            rec.get("budget_raw"),
            rec.get("runtime_minutes"),
            Json(rec.get("directors") or []),
            Json(rec.get("top_actors") or []),
            Json(rec.get("countries") or []),
            Json(rec.get("languages") or []),
            rec["extract_method"],
            rec["scraped_at"],
        )
        for rec in records
    ]

    with conn.cursor() as cur:
        execute_values(cur, insert_sql, rows)
    conn.commit()
    return len(rows)


def load_metrics_to_staging(conn, summary: RunMetricsSummary) -> None:
    """Menyimpan ringkasan metrik eksekusi ke tabel staging.ingestion_metrics."""
    insert_sql = """
        INSERT INTO staging.ingestion_metrics (
            run_id, source_name, started_at, finished_at, total_duration_sec,
            total_requests, success_count, failure_count, success_rate_pct,
            avg_latency_ms, p95_latency_ms, max_latency_ms, throughput_rps,
            total_html_bytes, completeness_pct, status_breakdown
        ) VALUES (
            %(run_id)s, %(source_name)s, %(started_at)s, %(finished_at)s, %(total_duration_sec)s,
            %(total_requests)s, %(success_count)s, %(failure_count)s, %(success_rate_pct)s,
            %(avg_latency_ms)s, %(p95_latency_ms)s, %(max_latency_ms)s, %(throughput_rps)s,
            %(total_html_bytes)s, %(completeness_pct)s, %(status_breakdown)s
        )
        ON CONFLICT (run_id) DO UPDATE SET
            finished_at = EXCLUDED.finished_at,
            total_duration_sec = EXCLUDED.total_duration_sec,
            success_count = EXCLUDED.success_count,
            failure_count = EXCLUDED.failure_count,
            success_rate_pct = EXCLUDED.success_rate_pct,
            avg_latency_ms = EXCLUDED.avg_latency_ms,
            p95_latency_ms = EXCLUDED.p95_latency_ms,
            max_latency_ms = EXCLUDED.max_latency_ms,
            throughput_rps = EXCLUDED.throughput_rps,
            total_html_bytes = EXCLUDED.total_html_bytes,
            completeness_pct = EXCLUDED.completeness_pct,
            status_breakdown = EXCLUDED.status_breakdown;
    """
    params = summary.to_dict()
    params["status_breakdown"] = Json(params["status_breakdown"])

    with conn.cursor() as cur:
        cur.execute(insert_sql, params)
    conn.commit()
