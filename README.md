# cavern-upload-test

Benchmark harness for **large and concurrent uploads** to an OpenCADC [cavern](https://github.com/opencadc/vos/tree/main/cavern) VOSpace service using the Python [`vos`](https://pypi.org/project/vos/) client and **OIDC Bearer tokens**.

Results and methodology are reported on Confluence:

**[Cavern large uploads](https://herzberg.atlassian.net/wiki/spaces/~412239941/pages/2663088129)**

This repository holds only the runnable harness. It does not modify the cavern/`vos` Java codebase.

## Upload model (important)

Cavern accepts **negotiate → single HTTPS PUT** of the entire file. There is **no** tus, resumable chunking, or parallel byte-range upload API. A failed PUT may leave a **truncated** node. Concurrent User Storage load means **multiple concurrent single-stream PUTs** (separate files), which this harness exercises in phase P2/P3.

## Assumed staging environment

| Item | Assumption |
|------|------------|
| Deploy | cavern on [`cadc-tomcat`](https://github.com/opencadc/docker-base/tree/main/cadc-tomcat) in Docker |
| Auth | `StandardIdentityManager` + OIDC; **Bearer** on negotiate and PUT |
| Registry | [https://reg.swesrc.chalmers.se](https://reg.swesrc.chalmers.se) |
| Volume | ~5 TB POSIX mount (technology-agnostic for the test) |
| Client | `vos>=3.6` (`vospace_token` / `--token`); prefer 3.7+ on Python 3.10+ |

Capture Tomcat `connectionTimeout` / `keepAliveTimeout` and any proxy idle timeouts when recording runs — long PUTs are sensitive to these.

## Setup

```bash
cd cavern-upload-test
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[test]"
cp .env.example .env
# edit .env: ACCESS_TOKEN=...  DEST_PREFIX=vos:.../large-upload-bench
```

Point `vos` / cadcutils at the Chalmers registry per your local OpenCADC client config (so destination schemes resolve to the staging cavern).

Generate fixtures (never committed; written under `./data` by default):

```bash
./scripts/gen_fixture.sh 1      # smoke
./scripts/gen_fixture.sh 100    # primary 100 GiB file (slow / large disk)
```

## Phases

| Phase | Command | Purpose |
|-------|---------|---------|
| P0 Smoke | `python -m cavern_upload_bench.cli p0` | 1 GiB auth + registry check |
| P1 Single | `python -m cavern_upload_bench.cli p1` | 100 GiB single-stream baseline |
| P2 Concurrent | `python -m cavern_upload_bench.cli p2 --concurrency 4` | N∈{1,2,4,8} parallel PUTs |
| P3 Aggregate | `python -m cavern_upload_bench.cli p3 --total-files 10 --concurrency 2` | ~1 TiB (10×100 GiB) |
| P4 Abort | `python -m cavern_upload_bench.cli p4 --mode abort --kill-after 30` | Mid-PUT kill / truncate |
| P4 Token | `python -m cavern_upload_bench.cli p4 --mode expired-token` | Invalid/expired Bearer |
| P4 Overwrite | `python -m cavern_upload_bench.cli p4 --mode overwrite` | Second PUT same path |

Makefile shortcuts: `make smoke`, `make single-100g`, `make concurrent CONCURRENCY=4`.

Metrics are written under `results/` (gitignored): per-run JSON plus `uploads.csv`.

### Auth

```bash
export ACCESS_TOKEN="<oidc-access-token>"
# or: --token "..."
# CLI tools: vcp --token "$ACCESS_TOKEN" local.bin "$DEST_PREFIX/file.bin"
```

`vos.Client(vospace_token=...)` causes cadcutils to send `Authorization: Bearer <token>`.

## Unit tests

```bash
pytest -q
```

These do **not** hit a live cavern.

## What not to commit

- `.env`, tokens, PEMs
- `data/*.bin` fixtures
- `results/*.csv` / `results/*.json` (summarize onto Confluence instead)
