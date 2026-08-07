from cavern_upload_bench.metrics import UploadResult, summarize_batch


def test_finalize_rates():
    r = UploadResult(
        phase="P1",
        run_id="abc",
        started_utc="2026-01-01T00:00:00Z",
        ended_utc="2026-01-01T00:01:40Z",
        wall_seconds=100.0,
        size_bytes=100 * 1024 * 1024,  # 100 MiB
        concurrency=1,
        source="/tmp/x",
        destination="vos:bench/x",
        success=True,
    )
    r.finalize_rates()
    assert r.mib_per_sec == 1.0
    assert abs(r.gib_per_sec - (1.0 / 1024)) < 1e-9


def test_summarize_batch():
    ok = UploadResult(
        phase="P2",
        run_id="a",
        started_utc="t0",
        ended_utc="t1",
        wall_seconds=50.0,
        size_bytes=50 * 1024 * 1024,
        concurrency=2,
        source="s",
        destination="d1",
        success=True,
    )
    bad = UploadResult(
        phase="P2",
        run_id="b",
        started_utc="t0",
        ended_utc="t1",
        wall_seconds=10.0,
        size_bytes=50 * 1024 * 1024,
        concurrency=2,
        source="s",
        destination="d2",
        success=False,
        error="boom",
    )
    summary = summarize_batch([ok, bad])
    assert summary["successes"] == 1
    assert summary["failures"] == 1
    assert summary["errors"] == ["boom"]
