"""Timed single-file upload via vos.Client.copy (single-stream HTTPS PUT)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from cavern_upload_bench.metrics import UploadResult, utc_now


def local_size(path: Path) -> int:
    return path.stat().st_size


def remote_size(client: Any, uri: str) -> Optional[int]:
    """Best-effort remote size via get_node / info APIs across vos versions."""
    try:
        if hasattr(client, "get_node"):
            node = client.get_node(uri)
            for attr in ("size", "get_info", "props"):
                if hasattr(node, "size") and node.size is not None:
                    return int(node.size)
            info = getattr(node, "attr", None) or getattr(node, "props", None)
            if isinstance(info, dict):
                for key in ("size", "contentLength", "Length"):
                    if key in info:
                        return int(info[key])
        if hasattr(client, "get_info"):
            info = client.get_info(uri)
            if isinstance(info, dict) and "size" in info:
                return int(info["size"])
            if hasattr(info, "get"):
                size = info.get("size")
                if size is not None:
                    return int(size)
    except Exception:
        return None
    return None


def ensure_parent(client: Any, dest_uri: str) -> None:
    """Create parent container nodes if vos.mkdir is available."""
    if "://" in dest_uri or dest_uri.startswith("vos:"):
        # vos:path/to/file -> parents
        body = dest_uri.split(":", 1)[-1].lstrip("/")
    else:
        body = dest_uri.lstrip("/")
    parts = body.split("/")
    if len(parts) < 2:
        return
    # Rebuild with original scheme prefix
    prefix = dest_uri[: dest_uri.rfind("/") + 1]
    # Walk parents from dest parent upward is hard without scheme rules;
    # create only the immediate parent directory string.
    parent = dest_uri.rsplit("/", 1)[0]
    if not parent or parent.endswith(":"):
        return
    try:
        if hasattr(client, "isdir") and client.isdir(parent):
            return
    except Exception:
        pass
    try:
        if hasattr(client, "mkdir"):
            # mkdir may need recursive creation; try leaf then ignore exists
            _mkdir_p(client, parent)
    except Exception:
        # Negotiation/PUT often creates the data node; parent must exist.
        pass


def _mkdir_p(client: Any, uri: str) -> None:
    scheme, _, path = uri.partition(":")
    if not path and "://" in uri:
        # not expected for vos:
        return
    path = path.lstrip("/")
    segments = [s for s in path.split("/") if s]
    built = f"{scheme}:"
    for seg in segments:
        built = f"{built}/{seg}" if not built.endswith(":") else f"{built}{seg}"
        # vos often wants vos:foo/bar without double slash after colon
        if built.startswith("vos:") and not built.startswith("vos:/"):
            # vos:home/... form
            pass
        try:
            if hasattr(client, "isdir") and client.isdir(built):
                continue
        except Exception:
            pass
        try:
            client.mkdir(built)
        except Exception:
            # Exists or no permission to probe — continue
            continue


def upload_file(
    client: Any,
    source: Path,
    destination: str,
    *,
    phase: str,
    run_id: str,
    concurrency: int = 1,
    verify_size: bool = True,
    create_parents: bool = True,
) -> UploadResult:
    """
    Upload *source* to *destination* with vos.Client.copy.

    Cavern performs a single-stream HTTPS PUT after transfer negotiation.
    There is no resume; failures may leave a truncated node.
    """
    source = Path(source)
    size = local_size(source)
    started = utc_now()
    t0 = time.perf_counter()
    error: Optional[str] = None
    success = False
    remote: Optional[int] = None

    try:
        if create_parents:
            ensure_parent(client, destination)
        client.copy(str(source), destination)
        success = True
        if verify_size:
            remote = remote_size(client, destination)
            if remote is not None and remote != size:
                success = False
                error = f"size mismatch: local={size} remote={remote}"
    except Exception as exc:  # noqa: BLE001 — surface any client/network error
        error = f"{type(exc).__name__}: {exc}"
        success = False
        try:
            remote = remote_size(client, destination)
        except Exception:
            remote = None

    wall = time.perf_counter() - t0
    ended = utc_now()
    return UploadResult(
        phase=phase,
        run_id=run_id,
        started_utc=started,
        ended_utc=ended,
        wall_seconds=wall,
        size_bytes=size,
        concurrency=concurrency,
        source=str(source.resolve()),
        destination=destination,
        success=success,
        error=error,
        remote_size_bytes=remote,
    )
