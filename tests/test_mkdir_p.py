"""Unit tests for parent URI helpers (no live cavern)."""

from __future__ import annotations

import errno
from typing import Dict, Set

import pytest

from cavern_upload_bench.upload import mkdir_p, parent_uri


def test_parent_uri():
    assert parent_uri("vos:home/u/bench/run1/smoke.bin") == "vos:home/u/bench/run1"
    assert parent_uri("vos:home/u/file.bin") == "vos:home/u"
    assert parent_uri("vos:file.bin") is None


class FakeClient:
    def __init__(self, existing: Set[str]):
        self.existing = set(existing)
        self.mkdir_calls: list = []

    def access(self, uri: str) -> bool:
        return uri.rstrip("/") in self.existing

    def mkdir(self, uri: str) -> None:
        uri = uri.rstrip("/")
        self.mkdir_calls.append(uri)
        if uri in self.existing:
            raise OSError(errno.EEXIST, "exists")
        self.existing.add(uri)


def test_mkdir_p_creates_missing_chain():
    client = FakeClient({"vos:home", "vos:home/u"})
    created = mkdir_p(client, "vos:home/u/bench/run1")
    assert created == ["vos:home/u/bench", "vos:home/u/bench/run1"]
    assert "vos:home/u/bench/run1" in client.existing


def test_mkdir_p_noop_when_exists():
    client = FakeClient({"vos:home/u/bench"})
    assert mkdir_p(client, "vos:home/u/bench") == []
    assert client.mkdir_calls == []


def test_mkdir_p_raises_on_hard_failure():
    class Boom(FakeClient):
        def mkdir(self, uri: str) -> None:
            raise RuntimeError("permission denied")

    client = Boom({"vos:home"})
    with pytest.raises(RuntimeError, match="failed to create container"):
        mkdir_p(client, "vos:home/u/bench")
