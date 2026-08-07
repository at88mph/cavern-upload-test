"""Concurrent multi-file uploads (distinct destinations, shared source)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Optional

from cavern_upload_bench.metrics import UploadResult
from cavern_upload_bench.upload import upload_file


def dest_for_index(dest_prefix: str, run_id: str, index: int) -> str:
    base = dest_prefix.rstrip("/")
    return f"{base}/{run_id}/f{index:03d}.bin"


def upload_concurrent(
    client_factory,
    source: Path,
    dest_prefix: str,
    *,
    phase: str,
    run_id: str,
    concurrency: int,
    count: Optional[int] = None,
) -> List[UploadResult]:
    """
    Upload the same local *source* to *concurrency* (or *count*) destinations.

    Each worker builds its own vos.Client via *client_factory* so sessions
    are not shared across threads.
    """
    n = count if count is not None else concurrency
    if n < 1:
        raise ValueError("concurrency/count must be >= 1")

    results: List[UploadResult] = []

    def _one(i: int) -> UploadResult:
        client = client_factory()
        dest = dest_for_index(dest_prefix, run_id, i)
        return upload_file(
            client,
            source,
            dest,
            phase=phase,
            run_id=f"{run_id}-{i:03d}",
            concurrency=concurrency,
        )

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(_one, i) for i in range(n)]
        for fut in as_completed(futures):
            results.append(fut.result())

    # Stable order for reporting
    results.sort(key=lambda r: r.destination)
    return results


def upload_aggregate(
    client_factory,
    source: Path,
    dest_prefix: str,
    *,
    phase: str,
    run_id: str,
    total_files: int,
    concurrency: int,
) -> List[UploadResult]:
    """
    Upload *total_files* copies in batches of *concurrency* (P3 aggregate).
    """
    all_results: List[UploadResult] = []
    for batch_start in range(0, total_files, concurrency):
        batch_n = min(concurrency, total_files - batch_start)
        batch_id = f"{run_id}-b{batch_start:04d}"

        def _factory():
            return client_factory()

        def _one(offset: int) -> UploadResult:
            i = batch_start + offset
            client = _factory()
            dest = dest_for_index(dest_prefix, run_id, i)
            return upload_file(
                client,
                source,
                dest,
                phase=phase,
                run_id=f"{run_id}-{i:04d}",
                concurrency=concurrency,
            )

        with ThreadPoolExecutor(max_workers=batch_n) as pool:
            futures = [pool.submit(_one, o) for o in range(batch_n)]
            for fut in as_completed(futures):
                all_results.append(fut.result())

        # silence unused
        _ = batch_id

    all_results.sort(key=lambda r: r.destination)
    return all_results
