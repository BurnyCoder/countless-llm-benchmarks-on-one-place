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

from llmbench.naming import parse_model_name, snapshots_compatible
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
    # "Placed" alone would pass a resolver that mints a model for every name (review M4 #5). At the review 9 of
    # 100 were models no registry lists (new ERNIE, preview and beta releases); far more means matching broke.
    methods = res_methods("lmarena").reindex(text.raw_model).value_counts()
    assert methods.get("new", 0) <= 15, methods.to_dict()


def res_methods(source: str) -> pd.Series:
    r = pd.read_csv(ROOT / "data" / "processed" / "resolution.csv")
    return r[r.source_id == source].set_index("raw_model")["method"]


def test_names_matched_by_key_share_a_model_only_with_compatible_dates():
    # Review M4 #1: within one source and benchmark, two names on one model must not be different releases. Curated
    # mappings (registry, group, alias) are exempt: Epoch's own groups may hold several dated versions on purpose.
    res = pd.read_csv(ROOT / "data" / "processed" / "resolution.csv")
    res = res[res.method.isin(["key", "new"])]
    bad = []
    for src in sorted(res.source_id.unique()):
        p = ROOT / "data" / "sources" / f"{src}.csv"
        if not p.is_file():
            continue
        rows = read_scores(p)[["raw_model", "raw_benchmark"]].drop_duplicates()
        rows = rows.merge(res[res.source_id == src], on="raw_model")
        for (_, _), g in rows.groupby(["model_id", "raw_benchmark"]):
            snaps = [parse_model_name(n).snapshot for n in g.raw_model.unique()]
            dated = [x for x in snaps if x]
            if any(not snapshots_compatible(a, b) for a in dated for b in dated) or (dated and None in snaps):
                bad.append((src, *g.iloc[0][["model_id", "raw_benchmark"]], sorted(g.raw_model.unique())))
    assert not bad, bad[:10]


def test_every_headline_cell_has_a_known_model_and_benchmark():
    cells = pd.read_csv(ROOT / "data" / "processed" / "cells.csv", usecols=["model_id", "benchmark_id"])
    models = set(pd.read_csv(ROOT / "data" / "processed" / "models.csv", usecols=["model_id"]).model_id)
    benchmarks = set(pd.read_csv(ROOT / "data" / "processed" / "benchmarks.csv", usecols=["id"]).id)
    assert set(cells.model_id) <= models and set(cells.benchmark_id) <= benchmarks
