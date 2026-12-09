"""Global publish gate: cell-count drop vs previous build and freshness of tier-A sources."""

from __future__ import annotations

from datetime import UTC, datetime

from llmbench.settings import GateSettings
from llmbench.validate import global_gate_failures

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
