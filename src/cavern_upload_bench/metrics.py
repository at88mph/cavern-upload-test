"""Timing helpers and CSV/JSON result writers."""

from __future__ import annotations

import csv
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


MIB = 1024 * 1024
GIB = 1024 * MIB


@dataclass
class UploadResult:
    phase: str
    run_id: str
    started_utc: str
    ended_utc: str
    wall_seconds: float
    size_bytes: int
    concurrency: int
    source: str
    destination: str
    success: bool
    error: Optional[str] = None
    remote_size_bytes: Optional[int] = None
    mib_per_sec: Optional[float] = None
    gib_per_sec: Optional[float] = None
    notes: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    def finalize_rates(self) -> None:
        if self.wall_seconds > 0 and self.size_bytes > 0 and self.success:
            self.mib_per_sec = (self.size_bytes / MIB) / self.wall_seconds
            self.gib_per_sec = (self.size_bytes / GIB) / self.wall_seconds


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def results_dir() -> Path:
    path = Path(os.environ.get("RESULTS_DIR", "results"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_json(result: UploadResult, path: Optional[Path] = None) -> Path:
    result.finalize_rates()
    out = path or results_dir() / f"{result.run_id}.json"
    payload = asdict(result)
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return out


def append_csv(result: UploadResult, path: Optional[Path] = None) -> Path:
    result.finalize_rates()
    out = path or results_dir() / "uploads.csv"
    row = asdict(result)
    # Flatten extra into a JSON string for CSV
    row["extra"] = json.dumps(row.get("extra") or {})
    fieldnames = list(row.keys())
    exists = out.exists()
    with out.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        if not exists:
            writer.writeheader()
        writer.writerow(row)
    return out


def summarize_batch(results: List[UploadResult]) -> Dict[str, Any]:
    ok = [r for r in results if r.success]
    failed = [r for r in results if not r.success]
    total_bytes = sum(r.size_bytes for r in ok)
    # Wall for concurrent: max end-start approximation using recorded walls
    wall = max((r.wall_seconds for r in results), default=0.0)
    agg_mib = (total_bytes / MIB) / wall if wall > 0 and total_bytes else None
    return {
        "count": len(results),
        "successes": len(ok),
        "failures": len(failed),
        "total_bytes_ok": total_bytes,
        "approx_aggregate_mib_per_sec": agg_mib,
        "errors": [r.error for r in failed if r.error],
    }
