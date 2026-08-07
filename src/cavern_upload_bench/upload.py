"""Timed single-file upload via vos.Client.copy (single-stream HTTPS PUT)."""

from __future__ import annotations

import errno
import logging
import os
import time
from pathlib import Path
from typing import Any, List, Optional

from cavern_upload_bench.metrics import UploadResult, utc_now

log = logging.getLogger(__name__)


def local_size(path: Path) -> int:
    return path.stat().st_size


def remote_size(client: Any, uri: str) -> Optional[int]:
    """Best-effort remote size via get_node / info APIs across vos versions."""
    try:
        if hasattr(client, "get_node"):
            node = client.get_node(uri)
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


def parent_uri(dest_uri: str) -> Optional[str]:
    """Return the container URI for a file destination, or None if none."""
    dest_uri = dest_uri.rstrip("/")
    parent = os.path.dirname(dest_uri)
    if not parent or parent.endswith(":") or parent == dest_uri:
        return None
    return parent


def _node_exists(client: Any, uri: str) -> bool:
    """True if uri exists (dir or file). Mirrors vos Client.access when present."""
    if hasattr(client, "access"):
        try:
            return bool(client.access(uri))
        except Exception:
            pass
    if hasattr(client, "isdir"):
        try:
            if client.isdir(uri):
                return True
        except Exception:
            pass
    if hasattr(client, "isfile"):
        try:
            if client.isfile(uri):
                return True
        except Exception:
            pass
    return False


def _is_exists_error(exc: BaseException) -> bool:
    if isinstance(exc, OSError) and getattr(exc, "errno", None) == errno.EEXIST:
        return True
    name = type(exc).__name__
    return name in ("AlreadyExistsException", "NodeAlreadyExistsException")


def mkdir_p(client: Any, container_uri: str) -> List[str]:
    """
    Create *container_uri* and any missing parents (vmkdir -p semantics).

    Returns the list of containers that were created (may be empty if all existed).
    Raises on mkdir failures other than already-exists.
    """
    if not container_uri:
        return []
    if not hasattr(client, "mkdir"):
        raise RuntimeError("vos client has no mkdir(); cannot create parents")

    if _node_exists(client, container_uri):
        return []

    # Walk up until an existing ancestor is found (same as vmkdir -p).
    missing: List[str] = []
    cursor = container_uri.rstrip("/")
    while cursor and not cursor.endswith(":") and not _node_exists(client, cursor):
        missing.append(os.path.basename(cursor))
        nxt = os.path.dirname(cursor)
        if nxt == cursor:
            break
        cursor = nxt

    if not missing:
        return []

    created: List[str] = []
    while missing:
        cursor = os.path.join(cursor, missing.pop())
        try:
            client.mkdir(cursor)
            created.append(cursor)
            log.info("created container %s", cursor)
        except Exception as exc:
            if _is_exists_error(exc):
                log.debug("container already exists: %s", cursor)
                continue
            raise RuntimeError(
                f"failed to create container {cursor}: {type(exc).__name__}: {exc}"
            ) from exc
    return created


def ensure_parent(client: Any, dest_uri: str) -> List[str]:
    """Create the parent container hierarchy for a file destination URI."""
    parent = parent_uri(dest_uri)
    if parent is None:
        return []
    return mkdir_p(client, parent)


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

    Creates missing parent containers first (mkdir -p). Cavern performs a
    single-stream HTTPS PUT after transfer negotiation; there is no resume.
    """
    source = Path(source)
    size = local_size(source)
    started = utc_now()
    t0 = time.perf_counter()
    error: Optional[str] = None
    success = False
    remote: Optional[int] = None
    notes = ""

    try:
        if create_parents:
            created = ensure_parent(client, destination)
            if created:
                notes = "created_parents=" + ",".join(created)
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
        notes=notes,
    )
