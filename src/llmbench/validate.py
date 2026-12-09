"""Data-quality gates: decide whether a freshly parsed source may replace its last-good data.

Global context:
    The daily refresh must never publish a broken upstream (renamed column, truncated file,
    unit change). Each source's last-good parsed CSV is committed; a refresh replaces it only
    if the new frame passes schema validation AND these gates. Thresholds live in
    config/settings.yaml (`gates:`) so they are documented and reviewable.

Local explanation:
    `source_gate_failures(new, old, gates, required)` returns a list of human-readable reasons; empty
    means "accept". Schema errors come from schema.validate_scores; the rest compare against last-good:
    total and per-benchmark row loss, lost benchmarks (any loss of a benchmark the curated catalog names),
    value shifts and run_by drift on rows matched by score_id. Each check exists because an upstream
    change slipped through without it (reports/reviews/2026-12-09-m1-review.md, findings 1-3).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pandas as pd

from llmbench.schema import validate_scores
from llmbench.settings import GateSettings


def source_gate_failures(
    new: pd.DataFrame, old: pd.DataFrame | None, gates: GateSettings, required: set[str] | frozenset = frozenset()
) -> list[str]:
    """Reasons to reject `new` in favour of last-good `old` (empty list => accept).

    `required` = raw benchmark names this source has in config/benchmarks.yaml; none of them may disappear.
    """
    reasons = validate_scores(new)
    if len(new) == 0:
        reasons.append("parsed 0 rows")
    if old is not None and len(old) > 0 and len(new) > 0:
        if len(new) < gates.min_row_ratio * len(old):  # Large row loss usually means a broken upstream file.
            reasons.append(f"row count dropped {len(old)} -> {len(new)} (< {gates.min_row_ratio:.0%} of last-good)")
        lost = set(old["raw_benchmark"]) - set(new["raw_benchmark"])
        if len(lost) > gates.max_benchmarks_lost:
            reasons.append(f"{len(lost)} benchmarks disappeared: {sorted(lost)[:5]}")
        if lost_curated := sorted(lost & set(required)):
            reasons.append(f"catalog benchmark(s) disappeared: {lost_curated[:5]}")
        reasons += _benchmark_row_drops(new, old, gates) + _matched_row_changes(new, old, gates)
    return reasons


def _benchmark_row_drops(new: pd.DataFrame, old: pd.DataFrame, gates: GateSettings) -> list[str]:
    """Benchmarks (with >= min_benchmark_rows last-good rows) that keep fewer than min_row_ratio of them."""
    before, after = old["raw_benchmark"].value_counts(), new["raw_benchmark"].value_counts()
    big = before[before >= gates.min_benchmark_rows]
    now = after.reindex(big.index).fillna(0).astype(int)
    dropped = big[now < gates.min_row_ratio * big]  # A vanished benchmark (now 0) is reported by the checks above.
    return [f"{b}: rows dropped {big[b]} -> {now[b]}" for b in sorted(dropped.index) if now[b] > 0]


def _matched_row_changes(new: pd.DataFrame, old: pd.DataFrame, gates: GateSettings) -> list[str]:
    """Value shifts per benchmark and run_by drift, on rows present in both frames (joined by score_id).

    A benchmark with fewer than 3 matched rows (its row ids changed too, e.g. a parser fix that re-keys a file)
    is compared by the ratio of its medians over all rows instead, so a scale change cannot hide behind new ids.
    """
    both = new[["score_id", "raw_benchmark", "value", "run_by"]].merge(
        old[["score_id", "value", "run_by"]], on="score_id", suffixes=("", "_old")
    )
    reasons = []
    nonzero = both[both["value_old"] != 0]
    ratio = (nonzero["value"] / nonzero["value_old"]).groupby(nonzero["raw_benchmark"])
    shift = ratio.median()[ratio.size() >= 3]  # Median of per-row ratios: robust to genuine single corrections.
    new_med, old_med = (f.groupby("raw_benchmark")["value"].agg(["median", "size"]) for f in (new, old))
    pooled = new_med.join(old_med, how="inner", suffixes=("_new", "_old"))  # pandas 3: suffixes, not l/rsuffix.
    pooled = pooled[(pooled["size_new"] >= 3) & (pooled["size_old"] >= 3) & (pooled["median_old"] != 0)]
    pooled = pooled.drop(shift.index, errors="ignore")
    shift = pd.concat([shift, pooled["median_new"] / pooled["median_old"]]).sort_index()
    for bench, med in shift.items():
        if not 1 / gates.max_value_shift <= med <= gates.max_value_shift:
            reasons.append(f"{bench}: values shift x{med:.3g} vs last-good (unit or scale change?)")
    changed = (both["run_by"] != both["run_by_old"]).mean() if len(both) >= gates.min_benchmark_rows else 0.0
    if changed > gates.max_run_by_change:
        reasons.append(f"run_by changed for {changed:.1%} of matched rows (> {gates.max_run_by_change:.0%})")
    return reasons


def _utc(stamp: str) -> datetime:
    """Parse a status time: "2026-12-09" (midnight UTC, what fetch.py writes) or an ISO timestamp with Z/offset."""
    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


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
        and now - _utc(st["last_success"]) <= timedelta(days=gates.stale_days)
    ]
    if not fresh:  # Also when the status file is missing or empty: nothing proves the data is fresh.
        reasons.append(f"no tier-A source succeeded in the last {gates.stale_days} days")
    return reasons
