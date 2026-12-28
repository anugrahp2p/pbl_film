# Data Engineering Film

PBL Kelompok 2 dengan tema **Film**. Proyek ini mengintegrasikan 3 sumber data film (**TMDB REST API**, **Wikipedia Scraping**, dan **IMDb CSV**) ke dalam _Data Warehouse_ PostgreSQL.

## Struktur Folder

```text
├── etl/
│   ├── extract/         # Skrip & data mentah
│   │   ├── api/         # TMDB REST API
│   │   ├── web/         # Wikipedia Web Scraping
│   │   └── csv/         # IMDb CSV Publik
│   └── transform_load/  # Skrip cleaning, DDL Star Schema, & load PostgreSQL
├── analytics/           # Query SQL untuk analisis
└── docs/                # ERD & dokumentasi proyek
```

## Cara Menjalankan

1. Instal dependensi: `pip install -r requirements.txt`
2. Buat database kosong di PostgreSQL, lalu salin `.env.example` menjadi `.env` dan isi `DATABASE_URL`.
3. Jalankan skrip ekstraksi pada `etl/extract/` (jika ingin menarik ulang data mentah).
4. Jalankan pipeline ETL di `etl/transform_load/` untuk memuat data ke PostgreSQL.
