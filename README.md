# cavern-upload-test

Benchmark harness for **large and concurrent uploads** to OpenCADC cavern (VOSpace) using the Python [`vos`](https://pypi.org/project/vos/) client and **OIDC Bearer tokens**.

| | |
|---|---|
| **Target cavern** | https://src.kawfee.ca/cavern |
| **Registry** | https://reg.swesrc.chalmers.se |
| **Results / methodology** | [Cavern large uploads](https://herzberg.atlassian.net/wiki/spaces/~412239941/pages/2663088129) |

This repo is the runnable harness only. It does not modify cavern or the `vos` Java codebase.

## Upload model

Cavern uses **negotiate → single HTTPS PUT** of the entire file. There is no tus, resumable chunking, or parallel byte-range upload. A failed PUT may leave a **truncated** node. Concurrent load means multiple independent single-stream PUTs (distinct destinations).

## Run checklist

1. **Client host** — ≥110 GiB free disk for the 100 GiB fixture.
2. **Install harness**
   ```bash
   git clone https://github.com/at88mph/cavern-upload-test.git
   cd cavern-upload-test
   python3 -m venv .venv && source .venv/bin/activate
   pip install -e ".[test]"
   cp .env.example .env
   ```
3. **Registry** — Configure `vos` / cadcutils so the destination URI scheme resolves to https://src.kawfee.ca/cavern (typically via https://reg.swesrc.chalmers.se).
4. **Auth** — Obtain an OIDC access token with write access; put it in `.env` or the environment:
   ```bash
   export ACCESS_TOKEN="<oidc-access-token>"
   ```
5. **Destination** — Set a writable prefix under this cavern:
   ```bash
   export DEST_PREFIX="<vos-uri>/large-upload-bench"
   # sanity check:
   vls --token "$ACCESS_TOKEN" "$DEST_PREFIX"
   ```
6. **Fixtures** (local only; never commit):
   ```bash
   ./scripts/gen_fixture.sh 1
   ./scripts/gen_fixture.sh 100
   ```
7. **P0 smoke** (1 GiB). The harness creates missing parent containers (`mkdir -p`) under `DEST_PREFIX` before PUT:
   ```bash
   python -m cavern_upload_bench.cli p0
   ```
8. **P1 baseline** (100 GiB single-stream PUT):
   ```bash
   python -m cavern_upload_bench.cli p1
   ```
9. **P2 concurrent** (repeat for N = 1, 2, 4, 8):
   ```bash
   python -m cavern_upload_bench.cli p2 --concurrency 1
   python -m cavern_upload_bench.cli p2 --concurrency 2
   python -m cavern_upload_bench.cli p2 --concurrency 4
   python -m cavern_upload_bench.cli p2 --concurrency 8
   ```
10. **P3 aggregate** (~1 TiB = 10 × 100 GiB):
    ```bash
    python -m cavern_upload_bench.cli p3 --total-files 10 --concurrency 2
    ```
11. **P4 resilience**
    ```bash
    python -m cavern_upload_bench.cli p4 --mode abort --kill-after 30
    python -m cavern_upload_bench.cli p4 --mode expired-token
    python -m cavern_upload_bench.cli p4 --mode overwrite
    ```
12. **Record** — Summarize `results/*.json` and `results/uploads.csv` onto the [Confluence page](https://herzberg.atlassian.net/wiki/spaces/~412239941/pages/2663088129). Note token lifetime and any ingress/Tomcat idle-timeout failures.

Makefile shortcuts: `make smoke`, `make single-100g`, `make concurrent CONCURRENCY=4`.

## Auth notes

```bash
export ACCESS_TOKEN="<oidc-access-token>"
# or: --token "..."
# CLI: vcp --token "$ACCESS_TOKEN" ./data/1GiB.bin "$DEST_PREFIX/smoke.bin"
```

`vos.Client(vospace_token=...)` sends `Authorization: Bearer <token>` (no X.509).

## Unit tests

```bash
pytest -q
```

These do **not** hit a live cavern.

## What not to commit

- `.env`, tokens, PEMs
- `data/*.bin` fixtures
- `results/*.csv` / `results/*.json` (summarize onto Confluence instead)
