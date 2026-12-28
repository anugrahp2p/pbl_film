# Web Scraping HTML (Wikipedia) -> PostgreSQL

Modul ini adalah bagian **Sumber 2 — Web Scraping HTML** (`etl/extract/web/`) untuk pipeline data film kelompok, menggunakan `requests` dan `BeautifulSoup4` (`lxml`) lalu menyimpan data mentah dan metrik eksekusi ke PostgreSQL.

## Cara Kerja Web Scraping
1. **Pengumpulan Daftar Film (`_collect_movie_candidates`)**
   - Mengambil tabel utama `table.wikitable` dari halaman `https://en.wikipedia.org/wiki/List_of_highest-grossing_films` (Top 50 film terlaris).
   - Jika target `--limit` > 50 (default `500`), scraper otomatis melanjutkan ke halaman daftar film tahunan (`https://en.wikipedia.org/wiki/List_of_American_films_of_<tahun>` untuk 2026 s.d. 2020), mengambil tautan judul film (`i a[href]`), menyaring duplikat URL, dan melewati tautan *redlink* (artikel yang belum tersedia).
2. **Ekstraksi Detail Infobox & Join Key (`parse_movie_article_html`)**
   - Mengunjungi tiap URL artikel film Wikipedia dan mem-parsing `table.infobox` untuk mengambil `directors` (*Directed by*), `top_actors` (*Starring*), `runtime_minutes` (*Running time*), `countries`, `languages`, `budget_raw`, dan `box_office_usd` (jika belum ada dari daftar utama).
   - Membersihkan tag catatan kaki `<sup>` agar teks bersih, serta mengekstrak `imdb_id` (`ttXXXXXXX`) dari tautan IMDb pada halaman artikel sebagai *join key* dengan sumber TMDB/OMDb API.
3. **Rate Limiting, Retry, & Pencatatan Metrik (`MetricsCollector`)**
   - Memberi jeda antar-request (`--delay`, default `0.5` detik) dan *retry* otomatis untuk status `429` / `5xx`.
   - Mencatat metrik tiap request dan ringkasannya: *success rate*, *avg / p95 / max latency (ms)*, *total duration*, *throughput (records/detik)*, total ukuran HTML (*bytes*), HTTP status breakdown, serta persentase kelengkapan field (*completeness*).
4. **Penyimpanan Staging & Batch Upsert (`db_loader.py`)**
   - Menyimpan hasil mentah ke file JSON lokal (`output/wiki_movies_<run_id>.json` & `output/metrics_<run_id>.json`).
   - Melakukan *batch upsert* per `--batch-size` (default `50` film) ke PostgreSQL tabel `staging.wiki_movies_raw` dan ringkasan metrik ke `staging.ingestion_metrics` menggunakan DDL `sql/01_staging_schema.sql`.

## Struktur File
- `main.py` — Entry point CLI untuk menjalankan scraping, mencatat metrik, dan memuat ke PostgreSQL.
- `scraper/__init__.py` — Inisialisasi paket `scraper`.
- `scraper/wiki_scraper.py` — Logika utama HTML scraping Wikipedia (`parse_highest_grossing_table`, `parse_annual_films_tables`, `parse_movie_article_html`, `WikipediaMovieScraper`).
- `scraper/metrics.py` — Pengukur metrik latency, throughput, status HTTP, dan kelengkapan data.
- `scraper/db_loader.py` — Loader PostgreSQL (`psycopg2`) untuk tabel staging dan log metrik.
- `sql/01_staging_schema.sql` — DDL tabel `staging.wiki_movies_raw` dan `staging.ingestion_metrics`.
- `requirements.txt` — Daftar library Python yang dibutuhkan.

## Cara Menjalankan
Jalankan dari dalam folder `etl/extract/web/`:

1. Install dependensi:
   ```bash
   pip install -r requirements.txt
   ```
2. Siapkan variabel environment (atau file `.env` di folder ini / root) untuk koneksi PostgreSQL:
   ```env
   PG_HOST=localhost
   PG_PORT=5432
   PG_DATABASE=movie_dw
   PG_USER=postgres
   PG_PASSWORD=your_password_here
   ```
3. Tes scraping tanpa database (hanya simpan JSON & metrik di `output/`):
   ```bash
   python main.py --limit 10 --skip-db
   ```
4. Jalankan penuh hingga load ke PostgreSQL (contoh 500 film):
   ```bash
   python main.py --limit 500
   ```
