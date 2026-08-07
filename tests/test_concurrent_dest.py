from cavern_upload_bench.concurrent import dest_for_index


def test_dest_for_index():
    assert (
        dest_for_index("vos:home/u/bench", "run1", 2)
        == "vos:home/u/bench/run1/f002.bin"
    )
    assert (
        dest_for_index("vos:home/u/bench/", "run1", 0)
        == "vos:home/u/bench/run1/f000.bin"
    )
