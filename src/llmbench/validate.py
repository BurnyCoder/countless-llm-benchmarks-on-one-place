"""Data-quality gates: decide whether a freshly parsed source may replace its last-good data.

Global context:
    The daily refresh must never publish a broken upstream (renamed column, truncated file,
    unit change). Each source's last-good parsed CSV is committed; a refresh replaces it only
    if the new frame passes schema validation AND these gates. Thresholds live in
    config/settings.yaml (`gates:`) so they are documented and reviewable.

Local explanation:
    `source_gate_failures(new, old, gates)` returns a list of human-readable reasons; empty means
    "accept". Schema errors come from schema.validate_scores; the rest compare against last-good.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd

from llmbench.schema import validate_scores
from llmbench.settings import GateSettings


def source_gate_failures(new: pd.DataFrame, old: pd.DataFrame | None, gates: GateSettings) -> list[str]:
    """Reasons to reject `new` in favour of last-good `old` (empty list => accept)."""
    reasons = validate_scores(new)
    if len(new) == 0:
        reasons.append("parsed 0 rows")
    if old is not None and len(old) > 0 and len(new) > 0:
        if len(new) < gates.min_row_ratio * len(old):  # Large row loss usually means a broken upstream file.
            reasons.append(f"row count dropped {len(old)} -> {len(new)} (< {gates.min_row_ratio:.0%} of last-good)")
        lost = set(old["raw_benchmark"]) - set(new["raw_benchmark"])
        if len(lost) > gates.max_benchmarks_lost:
            reasons.append(f"{len(lost)} benchmarks disappeared: {sorted(lost)[:5]}")
    return reasons


def global_gate_failures(
    n_cells: int, previous: dict | None, status: dict[str, dict], gates: GateSettings, now: datetime
) -> list[str]:
    """Reasons not to publish a build (empty => publish): too few cells, or no fresh tier-A source.

    `previous` is the last committed data/processed/summary.json; `status` is data/status/sources.json.
    """
    reasons = []
    if n_cells == 0:
        reasons.append("build produced 0 headline cells")
    prev = (previous or {}).get("n_cells") or 0
    if prev and n_cells < gates.min_cell_ratio * prev:
        reasons.append(f"headline cells dropped {prev} -> {n_cells} (< {gates.min_cell_ratio:.0%} of previous build)")
    fresh = [
        sid
        for sid, st in status.items()
        if st.get("tier") == "A"
        and st.get("last_success")
        and now - datetime.fromisoformat(st["last_success"].replace("Z", "+00:00")) <= timedelta(days=gates.stale_days)
    ]
    if not fresh:  # Also when the status file is missing or empty: nothing proves the data is fresh.
        reasons.append(f"no tier-A source succeeded in the last {gates.stale_days} days")
    return reasons
