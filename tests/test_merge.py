"""Headline-cell rule, flags and derived columns (merge.py) on small synthetic frames."""

from __future__ import annotations

import pandas as pd
import pytest

from llmbench.merge import EFFORT_RANK, headline_cells

BENCH = pd.DataFrame(
    [
        {"id": "b", "unit": "percent", "higher_is_better": True, "chance": 25.0, "ceiling": 100.0},
        {"id": "elo", "unit": "elo", "higher_is_better": True, "chance": None, "ceiling": None},
        {"id": "err", "unit": "percent", "higher_is_better": False, "chance": None, "ceiling": None},
    ]
)


def rows(*rs):
    base = {
        "benchmark_id": "b",
        "unit": "percent",
        "run_by": "third_party",
        "reasoning_effort": None,
        "scaffold": None,
        "shots": None,
        "tools": None,
        "eval_date": None,
        "source_as_of": "2026-12-08",
        "source_id": "s",
        "stderr": None,
        "ci_low": None,
        "ci_high": None,
        "raw_model": "x",
    }
    return pd.DataFrame([base | {"score_id": f"id{i}"} | r for i, r in enumerate(rs)])


def cell(df, model="m", bench="b"):
    c = headline_cells(df, BENCH, conflict_pp=5.0)
    return c[(c.model_id == model) & (c.benchmark_id == bench)].iloc[0]


def test_independent_beats_self_report_even_if_lower():
    c = cell(
        rows(
            {"model_id": "m", "value": 90.0, "run_by": "developer"},
            {"model_id": "m", "value": 70.0, "run_by": "third_party"},
        )
    )
    assert c.value == 70 and c.run_by == "third_party" and not c.not_independent and c.n_reports == 2


def test_highest_effort_then_budget_then_latest_date():
    assert EFFORT_RANK["max"] > EFFORT_RANK["xhigh"] > EFFORT_RANK["high"] > EFFORT_RANK["medium"]
    c = cell(
        rows(
            {"model_id": "m", "value": 50.0, "reasoning_effort": "high"},
            {"model_id": "m", "value": 40.0, "reasoning_effort": "max"},
            {"model_id": "m", "value": 60.0, "reasoning_effort": None},
        )
    )
    assert c.value == 40  # Effort decides, not the score: picking the max score would bias cells upward.
    c = cell(
        rows(
            {"model_id": "m", "value": 50.0, "reasoning_effort": "thinking", "raw_model": "a_16K"},
            {"model_id": "m", "value": 55.0, "reasoning_effort": "thinking", "raw_model": "a_32K"},
        )
    )
    assert c.value == 55
    c = cell(
        rows(
            {"model_id": "m", "value": 50.0, "eval_date": "2026-01-01"},
            {"model_id": "m", "value": 52.0, "eval_date": "2026-06-01"},
            {"model_id": "m", "value": 54.0, "eval_date": None},
        )
    )
    assert c.value == 52


def test_not_independent_and_conflict_flags():
    c = cell(rows({"model_id": "m", "value": 80.0, "run_by": "developer"}))
    assert c.not_independent
    c = cell(
        rows({"model_id": "m", "value": 80.0, "source_id": "a"}, {"model_id": "m", "value": 70.0, "source_id": "b"})
    )
    assert c.conflict and c.n_sources == 2  # Two independent reports, same config, 10 pp apart.
    c = cell(
        rows(
            {"model_id": "m", "value": 80.0, "reasoning_effort": "high"},
            {"model_id": "m", "value": 60.0, "reasoning_effort": "low"},
        )
    )
    assert not c.conflict  # Different efforts are different configurations, not a disagreement.


def test_percentile_headroom_and_direction():
    df = rows(
        {"model_id": "m1", "value": 40.0},
        {"model_id": "m2", "value": 70.0},
        {"model_id": "m3", "value": 100.0},
        {"model_id": "m1", "value": 1.0, "benchmark_id": "err"},
        {"model_id": "m2", "value": 9.0, "benchmark_id": "err"},
    )
    c = headline_cells(df, BENCH, conflict_pp=5.0).set_index(["model_id", "benchmark_id"])
    assert c.loc[("m3", "b"), "pct_within"] == 100 and c.loc[("m1", "b"), "pct_within"] == pytest.approx(33.3, abs=0.1)
    assert c.loc[("m2", "b"), "headroom_frac"] == pytest.approx(0.4)  # (100-70)/(100-25).
    assert c.loc[("m1", "err"), "pct_within"] > c.loc[("m2", "err"), "pct_within"]  # Lower error ranks higher.
    assert pd.isna(c.loc[("m1", "err"), "headroom_frac"])  # No chance/ceiling -> no headroom, not zero.


def test_one_cell_per_model_benchmark_and_deterministic():
    df = rows(*[{"model_id": f"m{i % 3}", "value": float(i)} for i in range(9)])
    a, b = headline_cells(df, BENCH, 5.0), headline_cells(df.sample(frac=1, random_state=1), BENCH, 5.0)
    assert len(a) == 3 and a.equals(b)  # Input order must not change the result.


def test_budgets_and_variants_are_separate_configurations():
    c = cell(
        rows(
            {"model_id": "m", "value": 28.6, "reasoning_effort": "thinking", "raw_model": "a_16K"},
            {"model_id": "m", "value": 11.6, "reasoning_effort": "thinking", "raw_model": "a_1K"},
        )
    )
    assert c.value == 28.6 and not c.conflict  # A 1K vs 16K thinking budget is not a disagreement between evaluators.
    c = cell(
        rows(
            {"model_id": "m", "value": 93.9, "reasoning_effort": "max", "scaffold": "with fallback"},
            {"model_id": "m", "value": 85.9, "reasoning_effort": "max"},
        )
    )
    assert c.value == 85.9 and pd.isna(c.scaffold) and not c.conflict  # The unmodified model wins the tie.


def test_unstated_effort_ranks_above_explicit_none():
    c = cell(
        rows(
            {"model_id": "m", "value": 81.3, "reasoning_effort": "none"},
            {"model_id": "m", "value": 90.9, "reasoning_effort": None},
        )
    )
    assert c.value == 90.9  # Unstated is usually the provider default, which is not "reasoning off".
    c = cell(
        rows(
            {"model_id": "m", "value": 50.0, "reasoning_effort": "unknown"},
            {"model_id": "m", "value": 40.0, "reasoning_effort": "minimal"},
        )
    )
    assert c.value == 40  # Any stated level above "none" still beats an unstated one.


def test_tie_broken_flag_only_when_tied_values_differ():
    c = cell(rows({"model_id": "m", "value": 13.3}, {"model_id": "m", "value": 48.4}))
    assert c.tie_broken and c.value == 13.3  # Same rule keys, different values: score_id decided ("id0").
    c = cell(rows({"model_id": "m", "value": 50.0}, {"model_id": "m", "value": 50.0}))
    assert not c.tie_broken  # Identical values: the choice does not change the number shown.
    c = cell(
        rows(
            {"model_id": "m", "value": 50.0, "eval_date": "2026-01-01"},
            {"model_id": "m", "value": 60.0, "eval_date": "2026-02-01"},
        )
    )
    assert not c.tie_broken  # Decided by a rule key (date), not by the hash.


def test_conflict_key_unifies_scaffold_spellings():
    c = cell(
        rows(
            {"model_id": "m", "value": 80.0, "scaffold": "Claude Code"},
            {"model_id": "m", "value": 60.0, "scaffold": "claude_code"},
        )
    )
    assert c.conflict  # One scaffold spelled two ways: a real 20-point disagreement.


def test_benchmarks_modal_shot_setting_wins():
    # Yi-34B-Chat BBH in Epoch's data: 51.4 at 0-shot and 71.7 at 3-shot from one paper (M1 review, finding 4).
    c = cell(
        rows(
            {"model_id": "m", "value": 51.4, "shots": "0"},
            {"model_id": "m", "value": 71.7, "shots": "3"},
            {"model_id": "o1", "value": 60.0, "shots": "3"},
            {"model_id": "o2", "value": 61.0, "shots": "3"},
        )
    )
    assert c.value == 71.7 and c.shots == "3" and not c.tie_broken  # 3-shot is this benchmark's usual protocol.
    assert not c.conflict  # Different shot settings are different configurations, not a disagreement.


def test_unstated_shots_rank_between_modal_and_other():
    c = cell(
        rows(
            {"model_id": "m", "value": 40.0, "shots": "0"},
            {"model_id": "m", "value": 45.0, "shots": None},
            {"model_id": "o1", "value": 60.0, "shots": "5"},
            {"model_id": "o2", "value": 61.0, "shots": "5"},  # 5-shot is the usual setting (2 models vs 1).
        )
    )
    assert c.value == 45.0


def test_tools_split_configurations():
    c = cell(
        rows({"model_id": "m", "value": 84.0, "tools": "search"}, {"model_id": "m", "value": 70.0, "tools": "none"})
    )
    assert not c.conflict


def test_model_usage_maps_exact_registry_ids_and_keeps_variants_apart():
    # Review M4 #4: a ":free" variant maps to its base model but stays its own series (no partial daily sums).
    from llmbench.merge import model_usage

    u = pd.DataFrame(
        {
            "date": ["2026-12-01", "2026-12-01", "2026-12-01", "2026-12-02"],
            "model_permaslug": ["a/x-1-20260101", "a/x-1-20260101:free", "a/unlisted", "a/x-1-20260101"],
            "total_tokens": [10, 5, 7, 3],
            "as_of": "2026-12-09",
        }
    )
    out = model_usage(u, {("openrouter", "a/x-1-20260101"): "a/x-1"}, {"a/x-1"})
    assert out.to_dict("list") == {
        "model_id": ["a/x-1", "a/x-1", "a/x-1"],
        "variant": ["a/x-1-20260101", "a/x-1-20260101", "a/x-1-20260101:free"],
        "date": ["2026-12-01", "2026-12-02", "2026-12-01"],
        "total_tokens": [10, 3, 5],
        "as_of": ["2026-12-09"] * 3,
    }
    assert model_usage(u, {("openrouter", "a/x-1-20260101"): "a/x-1"}, set()).empty  # No scores, no page.
