#!/usr/bin/env bash
# Generate non-sparse random fixtures for cavern upload benchmarks.
# Data is written under DATA_DIR (default: ./data) and must never be committed.
set -euo pipefail

SIZE_GIB="${1:-}"
DATA_DIR="${DATA_DIR:-./data}"

usage() {
  echo "Usage: $0 <size_gib>" >&2
  echo "  size_gib: 1 | 10 | 100  (GiB of /dev/urandom data)" >&2
  echo "  DATA_DIR=$DATA_DIR" >&2
  exit 1
}

[[ -n "$SIZE_GIB" ]] || usage
case "$SIZE_GIB" in
  1|10|100) ;;
  *)
    echo "Unsupported size: $SIZE_GIB (use 1, 10, or 100)" >&2
    exit 1
    ;;
esac

mkdir -p "$DATA_DIR"
OUT="${DATA_DIR}/${SIZE_GIB}GiB.bin"

if [[ -f "$OUT" ]]; then
  echo "Fixture already exists: $OUT"
  ls -lh "$OUT"
  exit 0
fi

echo "Writing ${SIZE_GIB} GiB from /dev/urandom -> $OUT"
# bs=1M keeps portable progress; count is SIZE_GIB * 1024 MiB
dd if=/dev/urandom of="$OUT" bs=1M count=$((SIZE_GIB * 1024)) status=progress
ls -lh "$OUT"
echo "Done."
