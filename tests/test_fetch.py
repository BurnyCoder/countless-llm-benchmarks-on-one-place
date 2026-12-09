"""Tests for fetch.py failure isolation, gates, unchanged-data detection and status reporting."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from llmbench import fetch as fetch_mod
from llmbench.fileio import read_json
from llmbench.schema import read_scores
from llmbench.sources.base import SourceAdapter, finalize_rows


class Dummy(SourceAdapter):
    """In-memory adapter whose payload size and failure mode tests can control."""

    id = "dummy"
    name = "Dummy"
    homepage = "https://example.org"
    data_url = "https://example.org/data"
    terms_url = "https://example.org/terms"
    license = "CC-BY-4.0"
    attribution = "Dummy"
    tier = "A"
    cadence = "daily"
    default_run_by = "third_party"
    redistribute = True
    n_rows = 10
    boom = False
    registry_boom = False

    def fetch(self, raw_dir: Path, http) -> None:
        if Dummy.boom:
            raise ConnectionError("upstream down")

    def benchmarks(self, raw_dir: Path) -> pd.DataFrame | None:
        if Dummy.registry_boom:
            raise ValueError("malformed registry json")
        return None

    def parse(self, raw_dir: Path) -> pd.DataFrame:
        rows = [
            {"raw_model": f"m{i}", "raw_benchmark": "b", "value": float(i), "unit": "percent"}
            for i in range(Dummy.n_rows)
        ]
        return finalize_rows(Dummy, rows, fetched_at="2026-12-08T00:00:00Z")


class Keyed(Dummy):
    id = "keyed"
    requires_env = ("OPENROUTER_API_KEY",)


@pytest.fixture
def registry(monkeypatch, tmp_root):
    Dummy.n_rows, Dummy.boom, Dummy.registry_boom = 10, False, False
    monkeypatch.setattr(fetch_mod, "REGISTRY", {"dummy": Dummy, "keyed": Keyed})
    return tmp_root


def status(root):
    return read_json(root / "data" / "status" / "sources.json")


def test_first_fetch_writes_last_good(registry):
    fetch_mod.run_fetch()
    assert len(read_scores(registry / "data" / "sources" / "dummy.csv")) == 10
    st = status(registry)
    assert st["dummy"]["status"] == "ok" and st["dummy"]["rows"] == 10
    assert st["keyed"]["status"] == "skipped"  # Missing secret -> skipped, not failed.


def test_failure_keeps_last_good(registry):
    fetch_mod.run_fetch()
    before = (registry / "data" / "sources" / "dummy.csv").read_bytes()
    Dummy.boom = True
    fetch_mod.run_fetch()
    assert (registry / "data" / "sources" / "dummy.csv").read_bytes() == before
    st = status(registry)["dummy"]
    assert st["status"] == "failed" and "upstream down" in st["error"] and st["rows"] == 10  # Last success kept.


def test_registry_error_publishes_nothing(registry):
    fetch_mod.run_fetch()
    before = (registry / "data" / "sources" / "dummy.csv").read_bytes()
    Dummy.n_rows, Dummy.registry_boom = 12, True  # New scores pass the gates, but the registry parse fails.
    fetch_mod.run_fetch()
    assert (registry / "data" / "sources" / "dummy.csv").read_bytes() == before  # All-or-nothing.
    assert status(registry)["dummy"]["status"] == "failed"


def test_forced_failure_via_env(registry, monkeypatch):
    monkeypatch.setenv("LLMBENCH_FORCE_FAIL", "dummy")
    fetch_mod.run_fetch()
    assert status(registry)["dummy"]["status"] == "failed"
    assert not (registry / "data" / "sources" / "dummy.csv").exists()


def test_row_drop_gate_rejects(registry):
    fetch_mod.run_fetch()
    Dummy.n_rows = 5  # 50% < 70% of last-good.
    fetch_mod.run_fetch()
    st = status(registry)["dummy"]
    assert st["status"] == "rejected" and "row count dropped" in st["error"]
    assert len(read_scores(registry / "data" / "sources" / "dummy.csv")) == 10


def test_unchanged_upstream_does_not_rewrite(registry):
    fetch_mod.run_fetch()
    path = registry / "data" / "sources" / "dummy.csv"
    mtime = path.stat().st_mtime_ns
    fetch_mod.run_fetch()
    assert path.stat().st_mtime_ns == mtime  # Identical data (ignoring fetched_at) => file untouched.


def test_disabled_source(registry, monkeypatch):
    monkeypatch.setenv("LLMBENCH_DISABLE", "dummy")
    fetch_mod.run_fetch()
    assert status(registry)["dummy"]["status"] == "disabled"


def test_offline_reparses_latest_raw_dir_and_keeps_last_success(registry):
    fetch_mod.run_fetch(only={"dummy"})
    first = status(registry)["dummy"]["last_success"]
    for day in ("2026-12-01", "2026-12-07"):
        (registry / "data" / "raw" / "dummy" / day).mkdir(parents=True, exist_ok=True)
    (registry / "data" / "raw" / "dummy" / "inspect").mkdir()  # Not a dated payload: ignored.
    assert fetch_mod._latest_raw_dir(registry / "data" / "raw" / "dummy").name == "2026-12-07"
    Dummy.boom = True  # Offline mode never calls fetch(), so a dead upstream does not matter.
    Dummy.n_rows = 12
    fetch_mod.run_fetch(only={"dummy"}, offline=True)
    st = status(registry)["dummy"]
    assert st["status"] == "ok" and st["rows"] == 12 and st["last_success"] == first


def test_offline_without_raw_payload_fails_and_keeps_last_good(registry):
    fetch_mod.run_fetch(only={"dummy"}, offline=True)
    assert status(registry)["dummy"]["status"] == "failed"
