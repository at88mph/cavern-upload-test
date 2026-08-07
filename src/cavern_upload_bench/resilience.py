"""P4 resilience helpers: abort mid-upload, overwrite, expired token."""

from __future__ import annotations

import multiprocessing
import time
from pathlib import Path
from typing import Any, List, Optional

from cavern_upload_bench.auth import make_client
from cavern_upload_bench.metrics import UploadResult, utc_now
from cavern_upload_bench.upload import local_size, remote_size, upload_file


def _upload_worker(source: str, destination: str, token: str, insecure: bool, q) -> None:
    try:
        client = make_client(token, insecure=insecure)
        client.copy(source, destination)
        q.put(("ok", None))
    except Exception as exc:  # noqa: BLE001
        q.put(("err", f"{type(exc).__name__}: {exc}"))


def abort_mid_upload(
    source: Path,
    destination: str,
    token: str,
    *,
    phase: str,
    run_id: str,
    kill_after_seconds: float = 15.0,
    insecure: bool = False,
) -> UploadResult:
    """
    Start an upload in a child process and kill it after *kill_after_seconds*.

    Documents cavern truncate-on-failure behavior (no resume).
    """
    source = Path(source)
    size = local_size(source)
    started = utc_now()
    t0 = time.perf_counter()
    q: multiprocessing.Queue = multiprocessing.Queue()
    proc = multiprocessing.Process(
        target=_upload_worker,
        args=(str(source), destination, token, insecure, q),
    )
    proc.start()
    proc.join(timeout=kill_after_seconds)
    killed = False
    if proc.is_alive():
        proc.terminate()
        proc.join(timeout=10)
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=5)
        killed = True
        error = f"aborted after {kill_after_seconds}s (SIGTERM/KILL)"
        success = False
    else:
        status, msg = q.get() if not q.empty() else ("err", "process exited without status")
        if status == "ok":
            # Finished before kill window — note that for the operator
            error = (
                f"upload finished before abort window ({kill_after_seconds}s); "
                "increase kill_after_seconds or use a larger/slower path"
            )
            success = True
        else:
            error = msg
            success = False

    wall = time.perf_counter() - t0
    remote = None
    try:
        client = make_client(token, insecure=insecure)
        remote = remote_size(client, destination)
    except Exception:
        pass

    notes = "killed=true" if killed else "killed=false"
    return UploadResult(
        phase=phase,
        run_id=run_id,
        started_utc=started,
        ended_utc=utc_now(),
        wall_seconds=wall,
        size_bytes=size,
        concurrency=1,
        source=str(source.resolve()),
        destination=destination,
        success=success,
        error=error,
        remote_size_bytes=remote,
        notes=notes,
    )


def expired_token_upload(
    source: Path,
    destination: str,
    bad_token: str,
    *,
    phase: str,
    run_id: str,
    insecure: bool = False,
) -> UploadResult:
    """Attempt upload with a deliberately invalid/expired Bearer token."""
    client = make_client(bad_token, insecure=insecure)
    result = upload_file(
        client,
        source,
        destination,
        phase=phase,
        run_id=run_id,
        concurrency=1,
        verify_size=False,
    )
    result.notes = "expired_or_invalid_token"
    return result


def overwrite_same_path(
    client: Any,
    source: Path,
    destination: str,
    *,
    phase: str,
    run_id: str,
) -> List[UploadResult]:
    """Upload twice to the same destination (full replace, not append)."""
    first = upload_file(
        client, source, destination, phase=phase, run_id=f"{run_id}-a", concurrency=1
    )
    second = upload_file(
        client, source, destination, phase=phase, run_id=f"{run_id}-b", concurrency=1
    )
    second.notes = "overwrite_second_put"
    first.notes = "overwrite_first_put"
    return [first, second]
