"""Modul pencatatan metrik performa dan kualitas data untuk pipeline ingestion."""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass
class RequestMetric:
    """Metrik tunggal untuk satu permintaan HTTP scraping."""

    url: str
    imdb_id: str | None
    status_code: int | None
    latency_ms: float
    html_bytes: int
    success: bool
    extract_method: str | None = None
    error: str | None = None


@dataclass
class RunMetricsSummary:
    """Ringkasan metrik keseluruhan untuk satu eksekusi pipeline."""

    run_id: str
    source_name: str
    started_at: str
    finished_at: str
    total_duration_sec: float
    total_requests: int
    success_count: int
    failure_count: int
    success_rate_pct: float
    avg_latency_ms: float
    p95_latency_ms: float
    max_latency_ms: float
    throughput_rps: float
    total_html_bytes: int
    completeness_pct: float
    status_breakdown: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Menghitung persentil secara linear dari daftar nilai terurut."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    idx = (len(sorted_values) - 1) * (pct / 100.0)
    low = math.floor(idx)
    high = math.ceil(idx)
    if low == high:
        return sorted_values[low]
    weight = idx - low
    return sorted_values[low] * (1.0 - weight) + sorted_values[high] * weight


def calculate_completeness(records: list[dict[str, Any]], required_fields: list[str]) -> float:
    """Menghitung persentase kelengkapan field non-kosong pada hasil scraping."""
    if not records or not required_fields:
        return 0.0
    total_cells = len(records) * len(required_fields)
    filled_cells = 0
    for rec in records:
        for field_name in required_fields:
            val = rec.get(field_name)
            if val is not None and val != "" and val != []:
                filled_cells += 1
    return round((filled_cells / total_cells) * 100.0, 2)


class MetricsCollector:
    """Pengumpul metrik latency, throughput, status HTTP, dan kelengkapan data."""

    def __init__(self, run_id: str, source_name: str = "wikipedia_html_bs4") -> None:
        self.run_id = run_id
        self.source_name = source_name
        self.started_at = datetime.now(timezone.utc)
        self.requests: list[RequestMetric] = []

    def add(self, metric: RequestMetric) -> None:
        """Menambahkan satu hasil pengukuran request."""
        self.requests.append(metric)

    def summarize(
        self,
        records: list[dict[str, Any]],
        required_fields: list[str] | None = None,
    ) -> RunMetricsSummary:
        """Menghitung ringkasan metrik akhir dari seluruh request dan record."""
        finished_at = datetime.now(timezone.utc)
        total_duration = max((finished_at - self.started_at).total_seconds(), 0.001)

        total_requests = len(self.requests)
        success_count = sum(1 for r in self.requests if r.success)
        failure_count = total_requests - success_count
        success_rate = round((success_count / total_requests) * 100.0, 2) if total_requests else 0.0

        latencies = sorted(r.latency_ms for r in self.requests)
        avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
        p95_latency = round(_percentile(latencies, 95.0), 2)
        max_latency = round(max(latencies), 2) if latencies else 0.0

        throughput = round(len(records) / total_duration, 3)
        total_bytes = sum(r.html_bytes for r in self.requests)

        target_fields = required_fields or [
            "title",
            "release_year",
            "worldwide_gross_usd",
            "directors",
            "top_actors",
            "imdb_id",
        ]
        completeness = calculate_completeness(records, target_fields)

        status_counts = Counter(
            str(r.status_code) if r.status_code is not None else "network_error"
            for r in self.requests
        )

        return RunMetricsSummary(
            run_id=self.run_id,
            source_name=self.source_name,
            started_at=self.started_at.isoformat(),
            finished_at=finished_at.isoformat(),
            total_duration_sec=round(total_duration, 3),
            total_requests=total_requests,
            success_count=success_count,
            failure_count=failure_count,
            success_rate_pct=success_rate,
            avg_latency_ms=avg_latency,
            p95_latency_ms=p95_latency,
            max_latency_ms=max_latency,
            throughput_rps=throughput,
            total_html_bytes=total_bytes,
            completeness_pct=completeness,
            status_breakdown=dict(status_counts),
        )

    def save_report(self, summary: RunMetricsSummary, output_dir: Path) -> Path:
        """Menyimpan laporan metrik lengkap (summary + per-request) ke file JSON."""
        output_dir.mkdir(parents=True, exist_ok=True)
        report_path = output_dir / f"metrics_{self.run_id}.json"
        payload = {
            "summary": summary.to_dict(),
            "requests": [asdict(r) for r in self.requests],
        }
        report_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return report_path
