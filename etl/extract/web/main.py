"""Entry point pipeline Web Scraping HTML Wikipedia -> File Staging & PostgreSQL."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from scraper.db_loader import (
    ensure_staging_schema,
    get_pg_connection,
    load_metrics_to_staging,
    load_movies_to_staging,
)
from scraper.metrics import MetricsCollector
from scraper.wiki_scraper import DEFAULT_ANNUAL_YEARS, WikipediaMovieScraper


def save_raw_json(records: list[dict], output_dir: Path, run_id: str) -> Path:
    """Menyimpan hasil scraping mentah ke file JSON di folder output/."""
    output_dir.mkdir(parents=True, exist_ok=True)
    out_path = output_dir / f"wiki_movies_{run_id}.json"
    out_path.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Wikipedia HTML Scraper -> PostgreSQL Staging")
    parser.add_argument(
        "--limit",
        type=int,
        default=int(os.getenv("WIKI_LIMIT", "500")),
        help="Jumlah film target yang diambil dari Wikipedia (default: 500)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=float(os.getenv("REQUEST_DELAY_SEC", "0.5")),
        help="Jeda antar request dalam detik untuk rate limiting (default: 0.5)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Simpan ke PostgreSQL setiap N film agar aman jika koneksi terputus (default: 50)",
    )
    parser.add_argument(
        "--years",
        type=int,
        nargs="+",
        default=DEFAULT_ANNUAL_YEARS,
        help="Daftar tahun film Wikipedia untuk target > 50 film",
    )
    parser.add_argument(
        "--skip-db",
        action="store_true",
        help="Lewati penyimpanan ke PostgreSQL (hanya simpan JSON & metrik lokal)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("output"),
        help="Direktori penyimpanan file JSON dan laporan metrik",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()

    run_id = datetime.now(timezone.utc).strftime("run_%Y%m%dT%H%M%SZ")
    collector = MetricsCollector(run_id=run_id, source_name="wikipedia_html_bs4")
    scraper = WikipediaMovieScraper(
        delay_sec=args.delay,
        timeout_sec=int(os.getenv("REQUEST_TIMEOUT_SEC", "15")),
        years=args.years,
    )

    conn = None
    total_loaded = 0
    if not args.skip_db:
        schema_path = Path("sql/01_staging_schema.sql")
        conn = get_pg_connection()
        ensure_staging_schema(conn, schema_path)

    def save_batch(batch: list[dict]) -> None:
        nonlocal total_loaded
        if conn is not None:
            inserted = load_movies_to_staging(conn, batch)
            total_loaded += inserted
            print(f"  [DB] Batch {inserted} film tersimpan (total: {total_loaded}).")

    try:
        print(f"[{run_id}] Memulai scraping Wikipedia (target limit={args.limit} film)...")
        records = scraper.scrape_top_movies(
            limit=args.limit,
            run_id=run_id,
            collector=collector,
            batch_size=args.batch_size,
            on_batch=save_batch if conn is not None else None,
        )

        summary = collector.summarize(records)
        raw_path = save_raw_json(records, args.output_dir, run_id)
        metrics_path = collector.save_report(summary, args.output_dir)

        print("\n=== RINGKASAN METRIK SCRAPING ===")
        print(f"Total film diambil : {len(records)}")
        print(f"Total HTTP request : {summary.total_requests} (sukses={summary.success_count}, gagal={summary.failure_count})")
        print(f"Success rate       : {summary.success_rate_pct}%")
        print(f"Avg / P95 / Max    : {summary.avg_latency_ms} ms / {summary.p95_latency_ms} ms / {summary.max_latency_ms} ms")
        print(f"Total durasi       : {summary.total_duration_sec} detik")
        print(f"Throughput         : {summary.throughput_rps} records/detik")
        print(f"Total HTML bytes   : {summary.total_html_bytes:,} bytes")
        print(f"Data completeness  : {summary.completeness_pct}%")
        print(f"File raw JSON      : {raw_path}")
        print(f"File metrik JSON   : {metrics_path}")

        if conn is not None:
            load_metrics_to_staging(conn, summary)
            print(f"\nBerhasil load {total_loaded} baris ke staging.wiki_movies_raw dan metrik ke staging.ingestion_metrics.")
        else:
            print("\n[--skip-db] Penyimpanan PostgreSQL dilewati.")
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    main()
