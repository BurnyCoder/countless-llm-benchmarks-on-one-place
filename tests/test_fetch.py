"""Tests for fetch.py failure isolation, gates, unchanged-data detection and status reporting."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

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
    as_of = "2026-12-08"
    notes: ClassVar[dict] = {}

    def fetch(self, raw_dir: Path, http) -> None:
        if Dummy.boom:
            raise ConnectionError("GET https://example.org/data?api_key=SECRET123 failed")

    def benchmarks(self, raw_dir: Path) -> pd.DataFrame | None:
        if Dummy.registry_boom:
            raise ValueError("malformed registry json")
        return None

    def parse(self, raw_dir: Path) -> pd.DataFrame:
        rows = [
            {"raw_model": f"m{i}", "raw_benchmark": "b", "value": float(i), "unit": "percent"}
            | {"source_as_of": Dummy.as_of, "attribution": f"Dummy, as of {Dummy.as_of}"}
            for i in range(Dummy.n_rows)
        ]
        self.notes = Dummy.notes
        return finalize_rows(Dummy, rows, fetched_at="2026-12-08T00:00:00Z")


class Keyed(Dummy):
    id = "keyed"
    requires_env = ("OPENROUTER_API_KEY",)


@pytest.fixture
def registry(monkeypatch, tmp_root):
    Dummy.n_rows, Dummy.boom, Dummy.registry_boom, Dummy.as_of, Dummy.notes = 10, False, False, "2026-12-08", {}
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
    assert st["status"] == "failed" and "ConnectionError" in st["error"] and st["rows"] == 10  # Last success kept.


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


# ---------------------------------------------------------------- M1 review (2026-12-09) regression tests


def test_corrupt_last_good_fails_only_that_source(registry):
    path = registry / "data" / "sources" / "dummy.csv"
    path.parent.mkdir(parents=True)
    path.write_text("<<<<<<< HEAD\nnot,a,score,file\n", encoding="utf-8")  # Merge-conflict debris.
    fetch_mod.run_fetch()  # Must not raise...
    st = status(registry)
    assert st["dummy"]["status"] == "failed" and st["keyed"]["status"] == "skipped"  # ...and other sources still run.


def test_error_messages_hide_query_strings(registry):
    Dummy.boom = True
    fetch_mod.run_fetch(only={"dummy"})
    err = status(registry)["dummy"]["error"]
    assert "SECRET123" not in err and "https://example.org/data" in err


def test_new_snapshot_date_alone_does_not_rewrite(registry):
    fetch_mod.run_fetch(only={"dummy"})
    path = registry / "data" / "sources" / "dummy.csv"
    mtime = path.stat().st_mtime_ns
    Dummy.as_of = "2026-12-09"  # Upstream rebuilt its export with identical data.
    fetch_mod.run_fetch(only={"dummy"})
    assert path.stat().st_mtime_ns == mtime and status(registry)["dummy"]["as_of"] == "2026-12-09"


def test_corrected_citation_template_rewrites(registry, monkeypatch):
    fetch_mod.run_fetch(only={"dummy"})
    path = registry / "data" / "sources" / "dummy.csv"
    orig = Dummy.parse

    def reworded(self, raw_dir):
        return orig(self, raw_dir).assign(attribution=f"Dummy dataset (CC BY 4.0), as of {Dummy.as_of}")

    monkeypatch.setattr(Dummy, "parse", reworded)
    fetch_mod.run_fetch(only={"dummy"})
    assert set(read_scores(path).attribution) == {"Dummy dataset (CC BY 4.0), as of 2026-12-08"}


def test_parse_notes_reach_the_status_file(registry):
    Dummy.notes = {"unmapped": {"new.csv": "no FileSpec"}}
    fetch_mod.run_fetch(only={"dummy"})
    assert status(registry)["dummy"]["notes"] == {"unmapped": {"new.csv": "no FileSpec"}}


def test_force_accepts_what_the_comparison_gates_reject(registry):
    fetch_mod.run_fetch(only={"dummy"})
    Dummy.n_rows = 5
    fetch_mod.run_fetch(only={"dummy"}, force=True)  # A reviewed parser change may legitimately drop rows.
    st = status(registry)["dummy"]
    assert st["status"] == "ok" and st["forced"] is True and st["rows"] == 5


def test_conflicting_records_with_one_id_reach_the_gate():
    base = {"raw_model": "m", "raw_benchmark": "b", "unit": "percent", "_row_key": "k"}
    rows = [base | {"value": 1.0}, base | {"value": 1.0}, base | {"value": 2.0}]
    df = finalize_rows(Dummy, [dict(r) for r in rows], fetched_at="2026-12-08T00:00:00Z")
    assert len(df) == 2  # The byte-identical copy is dropped; the conflicting one is kept so the gate sees it.
    from llmbench.schema import validate_scores

    assert validate_scores(df) == ["1 duplicate score_id values"]


def test_status_dates_have_day_precision_so_a_rerun_changes_nothing(registry):
    # M3: the refresh workflow commits only when files change. Second-precision timestamps would make every
    # run a commit; staleness is measured in days, so the date is all the status needs.
    fetch_mod.run_fetch()
    path = registry / "data" / "status" / "sources.json"
    first = path.read_bytes()
    st = status(registry)["dummy"]
    assert len(st["last_attempt"]) == 10 and len(st["last_success"]) == 10  # YYYY-MM-DD
    fetch_mod.run_fetch()
    assert path.read_bytes() == first
