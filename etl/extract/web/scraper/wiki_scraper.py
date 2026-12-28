"""Web scraper HTML Wikipedia (Multi-halaman Daftar Film & Detail Infobox Film).

Menggunakan requests + BeautifulSoup untuk mengekstrak ratusan hingga ribuan
film dari Wikipedia (Highest-Grossing + Daftar Film Tahunan) beserta sutradara,
aktor utama, durasi, negara, bahasa, box office, serta imdb_id.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag

from scraper.metrics import MetricsCollector, RequestMetric

WIKI_BASE_URL = "https://en.wikipedia.org"
WIKI_HIGHEST_GROSSING_URL = f"{WIKI_BASE_URL}/wiki/List_of_highest-grossing_films"
DEFAULT_ANNUAL_YEARS = [2026, 2025, 2024, 2023, 2022, 2021, 2020]

DEFAULT_HEADERS = {
    "User-Agent": "TelkomBigDataStudentProject/1.0 (https://en.wikipedia.org; educational-data-engineering)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

IMDB_ID_PATTERN = re.compile(r"imdb\.com/title/(tt\d{7,10})")


def _clean_text(element: Tag) -> str:
    """Membersihkan teks elemen HTML setelah menghapus tag catatan kaki <sup>."""
    clone = BeautifulSoup(str(element), "lxml")
    for sup in clone.select("sup"):
        sup.decompose()
    text = clone.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def _parse_int(value: str | None) -> int | None:
    """Mengambil angka integer dari string berformat koma/mata uang."""
    if not value:
        return None
    digits = re.sub(r"[^\d]", "", value)
    return int(digits) if digits else None


def _parse_usd_amount(value: str | None) -> int | None:
    """Mengonversi teks nominal USD seperti '$2.924 billion' atau '$54.1 million' ke integer."""
    if not value:
        return None
    cleaned = value.replace(",", "")
    match = re.search(r"\$\s*(\d+(?:\.\d+)?)\s*(billion|million)?", cleaned, re.IGNORECASE)
    if not match:
        return None
    number = float(match.group(1))
    unit = (match.group(2) or "").lower()
    if unit == "billion":
        return int(round(number * 1_000_000_000))
    if unit == "million":
        return int(round(number * 1_000_000))
    return int(round(number)) if number >= 1000 else None


def _parse_runtime_minutes(value: str | None) -> int | None:
    """Mengambil angka durasi dalam menit dari teks seperti '162 minutes'."""
    if not value:
        return None
    match = re.search(r"(\d+)\s*(?:min|minutes)", value, re.IGNORECASE)
    return int(match.group(1)) if match else _parse_int(value)


def _extract_list_items(td: Tag, limit: int = 10) -> list[str]:
    """Mengekstrak daftar nilai dari <td> infobox (baik <li>, <br>, maupun teks tunggal)."""
    clone = BeautifulSoup(str(td), "lxml")
    for sup in clone.select("sup"):
        sup.decompose()

    li_items = [re.sub(r"\s+", " ", li.get_text(" ", strip=True)) for li in clone.select("li")]
    items = [item for item in li_items if item]

    if not items:
        for br in clone.find_all("br"):
            br.replace_with("\n")
        raw = clone.get_text("\n", strip=True)
        items = [re.sub(r"\s+", " ", line).strip() for line in raw.splitlines() if line.strip()]

    return items[:limit]


def _normalize_header_map(row: Tag) -> dict[str, int]:
    """Memetakan nama kolom tabel Wikipedia ke indeks kolomnya."""
    headers: dict[str, int] = {}
    for idx, cell in enumerate(row.find_all(["th", "td"])):
        key = _clean_text(cell).lower()
        headers[key] = idx
    return headers


def _is_valid_wiki_article(href: str | None) -> bool:
    """Memastikan tautan mengarah ke artikel Wikipedia aktif (bukan redlink/file)."""
    if not href:
        return False
    if "redlink=1" in href or "action=edit" in href:
        return False
    return "/wiki/" in href and not any(
        ns in href for ns in ("/wiki/File:", "/wiki/Category:", "/wiki/Help:", "/wiki/Special:")
    )


def parse_highest_grossing_table(html: str, limit: int = 50) -> list[dict[str, Any]]:
    """Mem-parsing tabel utama di Wikipedia List of highest-grossing films."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table.wikitable")
    if not table:
        raise ValueError("Tabel wikitable tidak ditemukan di halaman Wikipedia.")

    rows = table.select("tr")
    if len(rows) < 2:
        raise ValueError("Tabel wikitable tidak memiliki baris data.")

    col_map = _normalize_header_map(rows[0])
    rank_idx = col_map.get("rank", 0)
    title_idx = col_map.get("title", 2)
    gross_idx = col_map.get("worldwide gross", 3)
    year_idx = col_map.get("year", 4)

    movies: list[dict[str, Any]] = []
    for row in rows[1:]:
        cells = row.find_all(["th", "td"])
        if len(cells) <= max(rank_idx, title_idx, gross_idx, year_idx):
            continue

        link = cells[title_idx].find("a", href=True)
        if not link or not _is_valid_wiki_article(link.get("href")):
            continue

        movies.append(
            {
                "rank_position": _parse_int(_clean_text(cells[rank_idx])),
                "title": _clean_text(link),
                "release_year": _parse_int(_clean_text(cells[year_idx])),
                "worldwide_gross_usd": _parse_usd_amount(_clean_text(cells[gross_idx])),
                "wiki_url": urljoin(WIKI_BASE_URL, link["href"]),
            }
        )
        if len(movies) >= limit:
            break

    if not movies:
        raise ValueError("Tidak ada baris film yang berhasil diekstrak dari tabel Wikipedia.")
    return movies


def parse_annual_films_tables(html: str, release_year: int, limit: int = 500) -> list[dict[str, Any]]:
    """Mem-parsing tabel daftar film tahunan (mis. List_of_American_films_of_2024).

    Menggunakan selector `i a` karena judul film di Wikipedia ditulis miring
    sehingga aman terhadap pergeseran kolom akibat `rowspan` pada tanggal rilis.
    """
    soup = BeautifulSoup(html, "lxml")
    tables = soup.select("table.wikitable")
    if not tables:
        return []

    movies: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for table in tables:
        for row in table.select("tr")[1:]:
            title_link = None
            for cell in row.find_all(["th", "td"]):
                candidate = cell.select_one("i a[href]")
                if candidate and _is_valid_wiki_article(candidate.get("href")):
                    title_link = candidate
                    break

            if not title_link:
                continue

            wiki_url = urljoin(WIKI_BASE_URL, title_link["href"])
            if wiki_url in seen_urls:
                continue
            seen_urls.add(wiki_url)

            movies.append(
                {
                    "rank_position": None,
                    "title": _clean_text(title_link),
                    "release_year": release_year,
                    "worldwide_gross_usd": None,
                    "wiki_url": wiki_url,
                }
            )
            if len(movies) >= limit:
                return movies

    return movies


def parse_movie_article_html(html: str) -> dict[str, Any]:
    """Mem-parsing infobox & tautan IMDb dari halaman artikel film Wikipedia."""
    soup = BeautifulSoup(html, "lxml")
    infobox = soup.select_one("table.infobox")

    directors: list[str] = []
    top_actors: list[str] = []
    countries: list[str] = []
    languages: list[str] = []
    runtime_minutes: int | None = None
    budget_raw: str | None = None
    box_office_usd: int | None = None

    if infobox:
        for tr in infobox.select("tr"):
            th = tr.find("th")
            td = tr.find("td")
            if not th or not td:
                continue

            label = _clean_text(th).lower()
            if label == "directed by":
                directors = _extract_list_items(td, limit=5)
            elif label == "starring":
                top_actors = _extract_list_items(td, limit=6)
            elif label == "running time":
                runtime_minutes = _parse_runtime_minutes(_clean_text(td))
            elif label in ("country", "countries"):
                countries = _extract_list_items(td, limit=5)
            elif label in ("language", "languages"):
                languages = _extract_list_items(td, limit=5)
            elif label == "budget":
                budget_raw = _clean_text(td)
            elif label == "box office":
                box_office_usd = _parse_usd_amount(_clean_text(td))

    imdb_id: str | None = None
    for anchor in soup.select("a[href]"):
        match = IMDB_ID_PATTERN.search(anchor.get("href", ""))
        if match:
            imdb_id = match.group(1)
            break

    return {
        "imdb_id": imdb_id,
        "directors": directors,
        "top_actors": top_actors,
        "runtime_minutes": runtime_minutes,
        "countries": countries,
        "languages": languages,
        "budget_raw": budget_raw,
        "box_office_usd": box_office_usd,
    }


class WikipediaMovieScraper:
    """Scraper HTML Wikipedia multi-halaman dengan pencatatan latency dan rate limiting."""

    def __init__(
        self,
        delay_sec: float = 0.5,
        timeout_sec: int = 15,
        max_retries: int = 2,
        years: list[int] | None = None,
    ) -> None:
        self.delay_sec = delay_sec
        self.timeout_sec = timeout_sec
        self.max_retries = max_retries
        self.years = years or DEFAULT_ANNUAL_YEARS
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)

    def _fetch_html(self, url: str) -> tuple[str | None, int | None, float, int, str | None]:
        """Mengambil HTML dengan pengukuran latency dan retry untuk error sementara."""
        last_status: int | None = None
        last_error: str | None = None
        total_latency_ms = 0.0

        for attempt in range(self.max_retries + 1):
            start = time.perf_counter()
            try:
                resp = self.session.get(url, timeout=self.timeout_sec)
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                total_latency_ms += elapsed_ms
                last_status = resp.status_code

                if resp.status_code == 200 and resp.text:
                    return resp.text, resp.status_code, round(total_latency_ms, 2), len(resp.content), None

                last_error = f"HTTP {resp.status_code}"
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    time.sleep(self.delay_sec * (attempt + 1))
                    continue
                return None, resp.status_code, round(total_latency_ms, 2), len(resp.content), last_error

            except requests.RequestException as exc:
                elapsed_ms = (time.perf_counter() - start) * 1000.0
                total_latency_ms += elapsed_ms
                last_error = str(exc)
                if attempt < self.max_retries:
                    time.sleep(self.delay_sec * (attempt + 1))
                    continue

        return None, last_status, round(total_latency_ms, 2), 0, last_error

    def _collect_movie_candidates(
        self,
        limit: int,
        collector: MetricsCollector,
    ) -> list[dict[str, Any]]:
        """Mengumpulkan kandidat URL film unik dari Highest-Grossing & daftar tahunan."""
        candidates: list[dict[str, Any]] = []
        seen_urls: set[str] = set()

        def add_unique(items: list[dict[str, Any]]) -> None:
            for item in items:
                url = item["wiki_url"]
                if url not in seen_urls:
                    seen_urls.add(url)
                    candidates.append(item)
                    if len(candidates) >= limit:
                        break

        # Sumber daftar 1: Highest-grossing films (hingga 50 film)
        chart_html, status, latency_ms, html_bytes, error = self._fetch_html(WIKI_HIGHEST_GROSSING_URL)
        if chart_html:
            try:
                parsed = parse_highest_grossing_table(chart_html, limit=limit)
                add_unique(parsed)
                collector.add(
                    RequestMetric(
                        url=WIKI_HIGHEST_GROSSING_URL,
                        imdb_id=None,
                        status_code=status,
                        latency_ms=latency_ms,
                        html_bytes=html_bytes,
                        success=True,
                        extract_method="bs4_wikitable",
                    )
                )
            except ValueError as exc:
                collector.add(
                    RequestMetric(
                        url=WIKI_HIGHEST_GROSSING_URL,
                        imdb_id=None,
                        status_code=status,
                        latency_ms=latency_ms,
                        html_bytes=html_bytes,
                        success=False,
                        error=str(exc),
                    )
                )
        else:
            collector.add(
                RequestMetric(
                    url=WIKI_HIGHEST_GROSSING_URL,
                    imdb_id=None,
                    status_code=status,
                    latency_ms=latency_ms,
                    html_bytes=html_bytes,
                    success=False,
                    error=error or "Gagal mengambil halaman chart Wikipedia",
                )
            )

        # Sumber daftar 2: Halaman daftar film tahunan jika target > 50 film
        for year in self.years:
            if len(candidates) >= limit:
                break
            if self.delay_sec > 0:
                time.sleep(self.delay_sec)

            annual_url = f"{WIKI_BASE_URL}/wiki/List_of_American_films_of_{year}"
            html, status, latency_ms, html_bytes, error = self._fetch_html(annual_url)
            if html:
                parsed = parse_annual_films_tables(html, release_year=year, limit=limit - len(candidates) + 50)
                add_unique(parsed)
                collector.add(
                    RequestMetric(
                        url=annual_url,
                        imdb_id=None,
                        status_code=status,
                        latency_ms=latency_ms,
                        html_bytes=html_bytes,
                        success=True,
                        extract_method="bs4_annual_table",
                    )
                )
            else:
                collector.add(
                    RequestMetric(
                        url=annual_url,
                        imdb_id=None,
                        status_code=status,
                        latency_ms=latency_ms,
                        html_bytes=html_bytes,
                        success=False,
                        error=error or f"Gagal mengambil daftar film tahun {year}",
                    )
                )

        return candidates[:limit]

    def scrape_top_movies(
        self,
        limit: int,
        run_id: str,
        collector: MetricsCollector,
        batch_size: int = 50,
        on_batch: Callable[[list[dict[str, Any]]], None] | None = None,
    ) -> list[dict[str, Any]]:
        """Menarik daftar film Wikipedia lalu memperkaya detail infobox tiap film."""
        candidates = self._collect_movie_candidates(limit=limit, collector=collector)
        if not candidates:
            return []

        enriched_records: list[dict[str, Any]] = []
        pending_batch: list[dict[str, Any]] = []

        for idx, base in enumerate(candidates, start=1):
            if self.delay_sec > 0:
                time.sleep(self.delay_sec)

            article_url = base["wiki_url"]
            article_html, d_status, d_latency, d_bytes, d_error = self._fetch_html(article_url)

            record: dict[str, Any] = {
                "run_id": run_id,
                "imdb_id": None,
                "rank_position": base["rank_position"],
                "title": base["title"],
                "release_year": base["release_year"],
                "worldwide_gross_usd": base["worldwide_gross_usd"],
                "budget_raw": None,
                "runtime_minutes": None,
                "directors": [],
                "top_actors": [],
                "countries": [],
                "languages": [],
                "wiki_url": article_url,
                "extract_method": "bs4_wikitable",
                "scraped_at": datetime.now(timezone.utc).isoformat(),
            }

            if article_html:
                detail = parse_movie_article_html(article_html)
                gross = record["worldwide_gross_usd"] or detail.pop("box_office_usd", None)
                detail.pop("box_office_usd", None)
                record.update(detail)
                record["worldwide_gross_usd"] = gross
                record["extract_method"] = "bs4_wikitable+infobox"
                collector.add(
                    RequestMetric(
                        url=article_url,
                        imdb_id=detail.get("imdb_id"),
                        status_code=d_status,
                        latency_ms=d_latency,
                        html_bytes=d_bytes,
                        success=True,
                        extract_method="bs4_infobox",
                    )
                )
            else:
                collector.add(
                    RequestMetric(
                        url=article_url,
                        imdb_id=None,
                        status_code=d_status,
                        latency_ms=d_latency,
                        html_bytes=d_bytes,
                        success=False,
                        error=d_error,
                    )
                )

            enriched_records.append(record)
            pending_batch.append(record)

            if idx % 25 == 0 or idx == len(candidates):
                print(f"  Progress scraping: {idx}/{len(candidates)} film selesai...")

            if on_batch and len(pending_batch) >= batch_size:
                on_batch(pending_batch)
                pending_batch = []

        if on_batch and pending_batch:
            on_batch(pending_batch)

        return enriched_records
