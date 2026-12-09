"""Global publish gate: cell-count drop vs previous build and freshness of tier-A sources."""

from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from llmbench.settings import GateSettings
from llmbench.sources.base import finalize_rows
from llmbench.validate import global_gate_failures, source_gate_failures

NOW = datetime(2026, 12, 9, tzinfo=UTC)
FRESH = {"epoch": {"tier": "A", "last_success": "2026-12-08T22:53:14Z"}}


def test_healthy_build_passes():
    assert global_gate_failures(1000, {"n_cells": 1000}, FRESH, GateSettings(), NOW) == []
    assert global_gate_failures(1000, None, FRESH, GateSettings(), NOW) == []  # First build: nothing to compare.


def test_cell_drop_blocks_publish():
    reasons = global_gate_failures(600, {"n_cells": 1000}, FRESH, GateSettings(), NOW)
    assert len(reasons) == 1 and "1000 -> 600" in reasons[0]


def test_stale_tier_a_blocks_publish():
    stale = {
        "epoch": {"tier": "A", "last_success": "2026-11-20T00:00:00Z"},
        "x": {"tier": "B", "last_success": "2026-12-08T00:00:00Z"},
    }
    assert any("tier-A" in r for r in global_gate_failures(1000, None, stale, GateSettings(), NOW))


def test_empty_build_blocks_publish():
    assert any("0 headline cells" in r for r in global_gate_failures(0, None, FRESH, GateSettings(), NOW))


def test_missing_status_is_not_fresh():
    assert any("tier-A" in r for r in global_gate_failures(1000, None, {}, GateSettings(), NOW))


# ---------------------------------------------------------------- per-source gates (M1 review, findings 1-3)


class Src:
    """Minimal stand-in for an adapter class: finalize_rows reads only these attributes."""

    id = "s"
    default_run_by = "third_party"
    license = "CC-BY-4.0"
    redistribute = True
    attribution = "s"
    homepage = "https://example.org"


def frame(counts: dict[str, int], factor: float = 1.0, run_by: dict[str, str] | None = None) -> pd.DataFrame:
    """Score rows: counts[benchmark] models each, value 10 + i/2 (x factor); row keys stable across calls."""
    rows = [
        {
            "raw_model": f"m{i}",
            "raw_benchmark": b,
            "value": (10.0 + i / 2) * factor,
            "unit": "percent",
            "_row_key": f"{b}{i}",
        }
        | ({"run_by": run_by[f"{b}{i}"]} if run_by and f"{b}{i}" in run_by else {})
        for b, n in counts.items()
        for i in range(n)
    ]
    return finalize_rows(Src, rows, fetched_at="2026-12-09T00:00:00Z")


def test_unchanged_source_passes():
    old = frame({"b1": 100, "b2": 40})
    assert source_gate_failures(frame({"b1": 100, "b2": 40}), old, GateSettings(), {"b1", "b2"}) == []


def test_catalog_benchmark_may_not_disappear():
    old, new = frame({"b1": 100, "b2": 5}), frame({"b1": 100})
    assert source_gate_failures(new, old, GateSettings()) == []  # One lost benchmark is within max_benchmarks_lost...
    reasons = source_gate_failures(new, old, GateSettings(), required={"b2"})
    assert any("catalog" in r and "b2" in r for r in reasons)  # ...but not when the catalog names it.


def test_per_benchmark_row_drop_is_rejected():
    old, new = frame({"b1": 100, "b2": 40}), frame({"b1": 100, "b2": 10})  # Total 79% passes, b2 keeps 25%.
    assert any("b2" in r and "40 -> 10" in r for r in source_gate_failures(new, old, GateSettings()))
    small = source_gate_failures(frame({"b1": 100, "b2": 3}), frame({"b1": 100, "b2": 10}), GateSettings())
    assert small == []  # Benchmarks with fewer than min_benchmark_rows last-good rows are exempt.


def test_value_shift_is_rejected():
    old = frame({"b1": 100, "b2": 40})
    new = pd.concat([frame({"b1": 100}), frame({"b2": 40}, factor=0.01)], ignore_index=True)  # b2 read as fractions.
    reasons = source_gate_failures(new, old, GateSettings())
    assert any("b2" in r and "shift" in r for r in reasons) and not any("b1" in r for r in reasons)


def test_value_shift_is_caught_when_row_ids_change_too():
    # Lech Mazur, 2026-12-09: a unit fix moved values 10x *and* re-keyed every row, so no row matched by score_id.
    old = frame({"b1": 100, "b2": 40})
    rekeyed = frame({"b2": 40}, factor=0.1).assign(score_id=lambda d: "x" + d["score_id"].str[1:])
    new = pd.concat([frame({"b1": 100}), rekeyed], ignore_index=True)
    reasons = source_gate_failures(new, old, GateSettings())
    assert any("b2" in r and "shift" in r for r in reasons) and not any("b1" in r for r in reasons)


def test_run_by_drift_is_rejected():
    old = frame({"b1": 100})
    drift = frame({"b1": 100}, run_by={f"b1{i}": "unknown" for i in range(10)})  # 10% of matched rows relabelled.
    assert any("run_by" in r for r in source_gate_failures(drift, old, GateSettings()))
    few = frame({"b1": 100}, run_by={"b10": "unknown"})
    assert source_gate_failures(few, old, GateSettings()) == []


def test_date_only_last_success_counts_as_fresh():
    fresh = {"epoch": {"tier": "A", "last_success": NOW.strftime("%Y-%m-%d")}}
    assert global_gate_failures(1000, None, fresh, GateSettings(), NOW) == []
    stale = {"epoch": {"tier": "A", "last_success": "2026-11-01"}}
    assert any("tier-A" in r for r in global_gate_failures(1000, None, stale, GateSettings(), NOW))
