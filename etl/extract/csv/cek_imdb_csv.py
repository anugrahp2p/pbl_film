from pathlib import Path
import pandas as pd

CSV_PATH = Path(__file__).resolve().parent / "results_with_crew.csv"


def main() -> None:
    df = pd.read_csv(CSV_PATH)

    print("=== Ringkasan===")
    print(f"File          : {CSV_PATH.name}")
    print(f"Jumlah Baris  : {len(df):,}")
    print(f"Jumlah Kolom  : {len(df.columns)}")
    print(f"Daftar Kolom  : {list(df.columns)}")

    print("\n===Tipe data dan Data Kosong ===")
    summary = pd.DataFrame({
        "dtype": df.dtypes.astype(str),
        "null_count": df.isna().sum(),
        "backslash_N_count": [(df[c].astype(str) == r"\N").sum() for c in df.columns],
        "unique_count": df.nunique(dropna=True),
    })
    print(summary.to_string())

    print("\n=== Cek Duplikasi===")
    print(f"Duplikat tconst (imdb_id) : {df['tconst'].duplicated().sum()}")
    print(f"Duplikat baris penuh      : {df.duplicated().sum()}")

    print("\n=== Statistik Kolom Numerik")
    num_cols = [c for c in ["startYear", "rank", "averageRating", "numVotes", "runtimeMinutes"] if c in df.columns]
    print(df[num_cols].describe().round(2).to_string())

    print("\n=== Cek Anomali Kolom ===")
    html_cols = [c for c in ["IMDbLink", "Title_IMDb_Link"] if c in df.columns]
    for col in html_cols:
        has_html = df[col].astype(str).str.contains("<a ", case=False, na=False).sum()
        print(f"Kolom '{col}' mengandung tag HTML mentah: {has_html:,} baris (perlu dihapus saat Transform)")

    genres_unique = sorted({g.strip() for val in df["genres"].dropna() for g in str(val).split(",") if g.strip()})
    print(f"Jumlah genre unik ({len(genres_unique)}): {', '.join(genres_unique)}")

    print("\n=== Sampel Data===")
    preview_cols = [c for c in ["tconst", "primaryTitle", "startYear", "averageRating", "numVotes", "runtimeMinutes", "genres"] if c in df.columns]
    print(df[preview_cols].head(5).to_string(index=False))


if __name__ == "__main__":
    main()
