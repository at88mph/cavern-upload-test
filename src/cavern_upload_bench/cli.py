"""CLI entrypoints for cavern upload benchmark phases P0–P4."""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from pathlib import Path
from typing import Callable, List, Optional

from cavern_upload_bench.auth import AuthError, load_access_token, make_client
from cavern_upload_bench.concurrent import upload_aggregate, upload_concurrent
from cavern_upload_bench.metrics import (
    UploadResult,
    append_csv,
    summarize_batch,
    write_json,
)
from cavern_upload_bench.resilience import (
    abort_mid_upload,
    expired_token_upload,
    overwrite_same_path,
)
from cavern_upload_bench.upload import upload_file


def _load_dotenv() -> None:
    """Minimal .env loader (no dependency): KEY=VALUE lines into os.environ."""
    env_path = Path(".env")
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key and key not in os.environ:
            os.environ[key] = value


def _fixture_path(size_gib: int, data_dir: Path) -> Path:
    path = data_dir / f"{size_gib}GiB.bin"
    if not path.is_file():
        raise SystemExit(
            f"Fixture not found: {path}\n"
            f"Generate with: DATA_DIR={data_dir} ./scripts/gen_fixture.sh {size_gib}"
        )
    return path


def _dest_prefix(args: argparse.Namespace) -> str:
    prefix = args.dest_prefix or os.environ.get("DEST_PREFIX") or ""
    prefix = prefix.strip().rstrip("/")
    if not prefix:
        raise SystemExit("DEST_PREFIX is required (env or --dest-prefix)")
    return prefix


def _run_id(args: argparse.Namespace) -> str:
    return args.run_id or uuid.uuid4().hex[:12]


def _persist(results: List[UploadResult]) -> None:
    for r in results:
        write_json(r)
        append_csv(r)
        status = "OK" if r.success else "FAIL"
        rate = f"{r.mib_per_sec:.2f} MiB/s" if r.mib_per_sec else "-"
        print(
            f"[{status}] {r.phase} {r.run_id} "
            f"{r.size_bytes} bytes in {r.wall_seconds:.1f}s ({rate}) -> {r.destination}"
        )
        if r.error:
            print(f"  error: {r.error}")
    summary = summarize_batch(results)
    print(
        f"summary: {summary['successes']}/{summary['count']} ok, "
        f"approx_agg_mib_s={summary['approx_aggregate_mib_per_sec']}"
    )


def _client_factory(args: argparse.Namespace) -> Callable:
    token = load_access_token(args.token)
    insecure = bool(args.insecure)
    resource_id = args.resource_id or os.environ.get("VOSPACE_RESOURCE_ID")

    def factory():
        return make_client(token, resource_id=resource_id, insecure=insecure)

    return factory


def cmd_p0(args: argparse.Namespace) -> int:
    """Smoke: 1 GiB (or --size-gib) single upload."""
    data_dir = Path(args.data_dir or os.environ.get("DATA_DIR", "data"))
    source = _fixture_path(args.size_gib, data_dir)
    prefix = _dest_prefix(args)
    run_id = _run_id(args)
    dest = f"{prefix}/{run_id}/smoke.bin"
    client = _client_factory(args)()
    result = upload_file(
        client, source, dest, phase="P0", run_id=run_id, concurrency=1
    )
    _persist([result])
    return 0 if result.success else 1


def cmd_p1(args: argparse.Namespace) -> int:
    """Single-stream 100 GiB (default) baseline."""
    data_dir = Path(args.data_dir or os.environ.get("DATA_DIR", "data"))
    source = _fixture_path(args.size_gib, data_dir)
    prefix = _dest_prefix(args)
    run_id = _run_id(args)
    dest = f"{prefix}/{run_id}/single.bin"
    client = _client_factory(args)()
    result = upload_file(
        client, source, dest, phase="P1", run_id=run_id, concurrency=1
    )
    _persist([result])
    return 0 if result.success else 1


def cmd_p2(args: argparse.Namespace) -> int:
    """Concurrent uploads at N=concurrency."""
    data_dir = Path(args.data_dir or os.environ.get("DATA_DIR", "data"))
    source = _fixture_path(args.size_gib, data_dir)
    prefix = _dest_prefix(args)
    run_id = _run_id(args)
    concurrency = args.concurrency
    results = upload_concurrent(
        _client_factory(args),
        source,
        prefix,
        phase="P2",
        run_id=run_id,
        concurrency=concurrency,
    )
    _persist(results)
    return 0 if all(r.success for r in results) else 1


def cmd_p3(args: argparse.Namespace) -> int:
    """Aggregate TB: upload total_files in batches of concurrency."""
    data_dir = Path(args.data_dir or os.environ.get("DATA_DIR", "data"))
    source = _fixture_path(args.size_gib, data_dir)
    prefix = _dest_prefix(args)
    run_id = _run_id(args)
    results = upload_aggregate(
        _client_factory(args),
        source,
        prefix,
        phase="P3",
        run_id=run_id,
        total_files=args.total_files,
        concurrency=args.concurrency,
    )
    _persist(results)
    return 0 if all(r.success for r in results) else 1


def cmd_p4(args: argparse.Namespace) -> int:
    """Resilience: abort | expired-token | overwrite."""
    data_dir = Path(args.data_dir or os.environ.get("DATA_DIR", "data"))
    # Prefer small fixture for abort/token tests unless overridden
    source = _fixture_path(args.size_gib, data_dir)
    prefix = _dest_prefix(args)
    run_id = _run_id(args)
    mode = args.mode
    results: List[UploadResult] = []

    if mode == "abort":
        token = load_access_token(args.token)
        dest = f"{prefix}/{run_id}/abort.bin"
        results.append(
            abort_mid_upload(
                source,
                dest,
                token,
                phase="P4-abort",
                run_id=run_id,
                kill_after_seconds=args.kill_after,
                insecure=bool(args.insecure),
            )
        )
    elif mode == "expired-token":
        bad = args.bad_token or "expired-invalid-token"
        dest = f"{prefix}/{run_id}/expired.bin"
        results.append(
            expired_token_upload(
                source,
                dest,
                bad,
                phase="P4-expired-token",
                run_id=run_id,
                insecure=bool(args.insecure),
            )
        )
    elif mode == "overwrite":
        client = _client_factory(args)()
        dest = f"{prefix}/{run_id}/overwrite.bin"
        results.extend(
            overwrite_same_path(
                client, source, dest, phase="P4-overwrite", run_id=run_id
            )
        )
    else:
        raise SystemExit(f"Unknown P4 mode: {mode}")

    _persist(results)
    # For abort/expired, "success" means the scenario behaved as expected for abort
    # (failure of upload). Operators interpret notes; exit 0 if harness completed.
    return 0


def _add_common(parser: argparse.ArgumentParser, *, default_size: int) -> None:
    parser.add_argument("--token", help="OIDC access token (else ACCESS_TOKEN)")
    parser.add_argument("--dest-prefix", help="VOSpace destination prefix")
    parser.add_argument("--run-id", help="Run identifier (default: random)")
    parser.add_argument(
        "--size-gib", type=int, default=default_size, choices=[1, 10, 100]
    )
    parser.add_argument("--data-dir", help="Fixture directory (default: ./data)")
    parser.add_argument("--resource-id", help="VOSpace resource ID override")
    parser.add_argument(
        "--insecure",
        action="store_true",
        help="Allow insecure TLS (staging)",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cavern-upload-bench",
        description=(
            "Large-file upload benchmarks against cavern (VOSpace) using vos "
            "and OIDC Bearer tokens. Single-stream HTTPS PUT; no chunked resume."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p0 = sub.add_parser("p0", help="Smoke upload (default 1 GiB)")
    _add_common(p0, default_size=1)
    p0.set_defaults(func=cmd_p0)

    p1 = sub.add_parser("p1", help="Single-stream baseline (default 100 GiB)")
    _add_common(p1, default_size=100)
    p1.set_defaults(func=cmd_p1)

    p2 = sub.add_parser("p2", help="Concurrent uploads")
    _add_common(p2, default_size=100)
    p2.add_argument(
        "--concurrency",
        type=int,
        default=int(os.environ.get("CONCURRENCY", "1")),
        choices=[1, 2, 4, 8],
    )
    p2.set_defaults(func=cmd_p2)

    p3 = sub.add_parser("p3", help="Aggregate multi-file TB campaign")
    _add_common(p3, default_size=100)
    p3.add_argument(
        "--concurrency",
        type=int,
        default=int(os.environ.get("CONCURRENCY", "2")),
        choices=[1, 2, 4, 8],
    )
    p3.add_argument(
        "--total-files",
        type=int,
        default=10,
        help="Number of 100 GiB files (10 ~= 1 TiB)",
    )
    p3.set_defaults(func=cmd_p3)

    p4 = sub.add_parser("p4", help="Resilience scenarios")
    _add_common(p4, default_size=1)
    p4.add_argument(
        "--mode",
        required=True,
        choices=["abort", "expired-token", "overwrite"],
    )
    p4.add_argument(
        "--kill-after",
        type=float,
        default=15.0,
        help="Seconds before aborting mid-upload (abort mode)",
    )
    p4.add_argument(
        "--bad-token",
        help="Token to use for expired-token mode (default: invalid stub)",
    )
    p4.set_defaults(func=cmd_p4)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    _load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except AuthError as exc:
        print(f"auth error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
