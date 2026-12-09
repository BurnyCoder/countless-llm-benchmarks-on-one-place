"""Invariants of the committed data (data/sources, data/processed): run in CI and before every refresh commit.

Global context:
    These read the repository's own data, not fixtures, so they check what the site will publish. Thresholds leave
    room for a few new upstream names a day: a failing invariant blocks the daily commit for every source, so it
    must flag a regression, not one new model that still needs a reviewed alias (those show in unresolved.csv and
    in the job summary).
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from llmbench.schema import read_scores

ROOT = Path(__file__).resolve().parents[1]
LMARENA = ROOT / "data" / "sources" / "lmarena.csv"


@pytest.mark.skipif(not LMARENA.is_file(), reason="LMArena not fetched yet")
def test_top_100_lmarena_text_models_are_resolved_or_ignored():
    # Plan M4 verification. At the M4 review (2026-12-09) all 100 were placed; >= 95 tolerates new names until a
    # human reviews them, while a resolver regression (dozens unplaced) still fails.
    text = read_scores(LMARENA).query("raw_benchmark == 'text_style_control'").nlargest(100, "value")
    placed = set(pd.read_csv(ROOT / "data" / "processed" / "resolution.csv").query("source_id == 'lmarena'").raw_model)
    aliases = yaml.safe_load((ROOT / "config" / "model_aliases.yaml").read_text(encoding="utf-8")) or {}
    ignored = set((aliases.get("ignore") or {}).get("lmarena") or [])
    missing = sorted(set(text.raw_model) - placed - ignored)
    assert len(missing) <= 5, missing


def test_every_headline_cell_has_a_known_model_and_benchmark():
    cells = pd.read_csv(ROOT / "data" / "processed" / "cells.csv", usecols=["model_id", "benchmark_id"])
    models = set(pd.read_csv(ROOT / "data" / "processed" / "models.csv", usecols=["model_id"]).model_id)
    benchmarks = set(pd.read_csv(ROOT / "data" / "processed" / "benchmarks.csv", usecols=["id"]).id)
    assert set(cells.model_id) <= models and set(cells.benchmark_id) <= benchmarks
