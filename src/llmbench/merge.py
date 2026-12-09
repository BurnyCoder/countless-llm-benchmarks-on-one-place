"""Merge resolved score rows into the models x benchmarks matrix and the model/benchmark tables.

Global context:
    After resolution every score row has a model_id and a benchmark_id, but one (model, benchmark) pair can
    have many rows: several sources, efforts, scaffolds, dates. The site's matrix shows one *headline* score
    per pair and keeps the others one click away (provenance), so the rule choosing the headline must be
    fixed in advance and must not look at the score itself (plan "Core schema", cells).

Local explanation:
    Headline rule, in order (never the value itself): independent run (maintainer / third party) over
    developer-reported or unknown; highest reasoning effort (EFFORT_RANK; unstated just above "none"); larger thinking
    budget; no scaffold over a scaffold; the benchmark's usual shot setting (the most common stated one; unstated in
    between); latest eval date; latest source snapshot; smallest score_id (determinism).
    Picking the *highest score* instead would bias every cell upward (max of noisy measurements), so it is
    deliberately not used.
    Flags: not_independent (no independent row); conflict (independent percent-unit rows sharing the headline's
    effort, budget, scaffold, tools and shots differ by more than conflict_pp points); tie_broken (another report
    ties on every rule key with a different value, so score_id decided). Derived: pct_within (percentile of the
    value among the benchmark's headline cells, direction-aware) and headroom_frac ((ceiling - value) /
    (ceiling - chance), percent benchmarks with known chance and ceiling only; negative when a score exceeds the
    stated ceiling, above 1 when it is below chance).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from llmbench.catalog import Benchmark, alias_index
from llmbench.fileio import write_csv, write_json
from llmbench.naming import parse_model_name
from llmbench.resolve import Resolution
from llmbench.schema import INDEPENDENT_RUN_BY, SCORE_COLUMNS, read_scores

log = logging.getLogger(__name__)

# Higher = more reasoning. "thinking" (extended thinking with an unstated or token-budgeted level) sits between
# medium and high. An unstated effort ("unknown"/missing) ranks UNSTATED_RANK, just above an explicit "none": it is
# usually the provider default, which for a reasoning model is not "reasoning off" (review 2026-12-09, finding 2).
EFFORT_RANK: dict[str, float] = {
    "none": 0,
    "minimal": 1,
    "low": 2,
    "medium": 3,
    "thinking": 3.5,
    "high": 4,
    "xhigh": 5,
    "max": 6,
}
UNSTATED_RANK = 0.5
# Sort keys of the headline rule after model/benchmark, all descending; the final tie-break is score_id ascending.
RULE_KEYS = ["_indep", "_effort", "_budget", "_plain", "_proto", "_date", "_asof"]
CELL_COLUMNS = [
    "model_id",
    "benchmark_id",
    "value",
    "unit",
    "stderr",
    "ci_low",
    "ci_high",
    "score_id",
    "source_id",
    "run_by",
    "reasoning_effort",
    "scaffold",
    "tools",
    "shots",
    "eval_date",
    "n_reports",
    "n_sources",
    "not_independent",
    "conflict",
    "tie_broken",
    "pct_within",
    "headroom_frac",
]
BENCHMARK_TABLE_COLUMNS = [
    "id",
    "name",
    "category",
    "curated",
    "description",
    "page_url",
    "homepage",
    "paper",
    "creator",
    "domains",
    "unit",
    "higher_is_better",
    "chance",
    "ceiling",
    "release_date",
    "superseded_by",
    "in_composite",
    "frozen",
    "notes",
    "sources",
    "n_models",
    "n_scores",
    "frontier_value",
    "frontier_model",
    "last_eval_date",
]


def attach_ids(scores: pd.DataFrame, resolution: pd.DataFrame, aliases: dict[tuple[str, str], str]) -> pd.DataFrame:
    """Add model_id (resolution table) and benchmark_id (exact catalog aliases); drop rows without either."""
    df = scores.merge(resolution[["source_id", "raw_model", "model_id"]], on=["source_id", "raw_model"], how="left")
    df["benchmark_id"] = [aliases.get(k) for k in zip(df["source_id"], df["raw_benchmark"], strict=True)]
    missing_model, missing_bench = df["model_id"].isna(), df["benchmark_id"].isna()
    if missing_model.any() or missing_bench.any():
        log.warning(
            "merge: dropped %d rows without model id, %d without benchmark id (unmapped: %s)",
            missing_model.sum(),
            missing_bench.sum(),
            sorted(set(df.loc[missing_bench, "raw_benchmark"]))[:10],
        )
    return df[~missing_model & ~missing_bench].reset_index(drop=True)


def _usual_shots(df: pd.DataFrame) -> pd.Series:
    """Most common stated shot setting per benchmark, counting each (model, setting) once; ties -> smallest string.

    The headline then compares like with like (Yi-34B-Chat BBH: 51.4 at 0-shot vs 71.7 at 3-shot, one paper).
    """
    stated = df.dropna(subset=["shots"]).drop_duplicates(["benchmark_id", "model_id", "shots"])
    counts = stated.groupby(["benchmark_id", "shots"]).size().reset_index(name="n")
    counts = counts.sort_values(["benchmark_id", "n", "shots"], ascending=[True, False, True], kind="mergesort")
    return counts.drop_duplicates("benchmark_id").set_index("benchmark_id")["shots"]


def _rank_keys(df: pd.DataFrame) -> pd.DataFrame:
    """Columns the headline rule sorts on (all descending except score_id)."""
    budgets = {r: parse_model_name(r).budget or 0 for r in df["raw_model"].unique()}
    usual = df["shots"] == df["benchmark_id"].map(_usual_shots(df))
    return pd.DataFrame(
        {
            "_indep": df["run_by"].isin(INDEPENDENT_RUN_BY).astype(int),
            "_effort": df["reasoning_effort"].map(EFFORT_RANK).fillna(UNSTATED_RANK),
            "_budget": df["raw_model"].map(budgets),
            "_plain": df["scaffold"].isna().astype(int),  # Unmodified model (no scaffold/variant) wins ties.
            "_proto": np.where(df["shots"].isna(), 0.5, usual.astype(float)),  # Usual 1 > unstated 0.5 > other 0.
            "_date": df["eval_date"].fillna("").astype(str),  # "" sorts first ascending -> last descending.
            "_asof": df["source_as_of"].fillna("").astype(str),
        },
        index=df.index,
    )


def headline_cells(scores: pd.DataFrame, benchmarks: pd.DataFrame, conflict_pp: float) -> pd.DataFrame:
    """One row per (model_id, benchmark_id) chosen by the headline rule, with flags and derived columns."""
    keys = ["model_id", "benchmark_id"]
    df = pd.concat([scores, _rank_keys(scores)], axis=1).sort_values(
        [*keys, *RULE_KEYS, "score_id"],
        ascending=[True, True] + [False] * len(RULE_KEYS) + [True],
        kind="mergesort",
    )
    g = df.groupby(keys, sort=False)
    stats = g.agg(n_reports=("score_id", "size"), n_sources=("source_id", "nunique"), _any_indep=("_indep", "max"))
    head = g.head(1).set_index(keys).join(stats)  # Joined by key, never by position.
    head["not_independent"] = head["_any_indep"] == 0
    head["tie_broken"] = _tie_broken(df, head)
    head = head.reset_index()
    head["conflict"] = _conflicts(df, head, conflict_pp)
    meta = benchmarks.set_index("id")
    hib = head["benchmark_id"].map(meta["higher_is_better"]).fillna(True).astype(bool)
    signed = head["value"].where(hib, -head["value"])
    head["pct_within"] = (signed.groupby(head["benchmark_id"]).rank(pct=True, method="average") * 100).round(1)
    chance = pd.to_numeric(head["benchmark_id"].map(meta["chance"]), errors="coerce")
    ceiling = pd.to_numeric(head["benchmark_id"].map(meta["ceiling"]), errors="coerce")
    ok = (head["unit"] == "percent") & chance.notna() & ceiling.notna() & (ceiling > chance)
    head["headroom_frac"] = np.where(ok, (ceiling - head["value"]) / (ceiling - chance), np.nan)
    return head[CELL_COLUMNS].reset_index(drop=True)


def _tie_broken(df: pd.DataFrame, head: pd.DataFrame) -> np.ndarray:
    """True where another report ties the headline on every rule key but has a different value.

    Such a headline is decided only by the score_id hash: deterministic but arbitrary, so it is flagged rather than
    hidden (review 2026-12-09, finding 3). `head` is indexed by (model_id, benchmark_id).
    """
    both = df.join(head[[*RULE_KEYS, "value"]], on=["model_id", "benchmark_id"], suffixes=("", "_h"))
    same_rule = (both[RULE_KEYS].to_numpy() == both[[f"{k}_h" for k in RULE_KEYS]].to_numpy()).all(axis=1)
    tied = both.loc[same_rule & ((both["value"] - both["value_h"]).abs() > 1e-9), ["model_id", "benchmark_id"]]
    return head.index.isin(pd.MultiIndex.from_frame(tied))


def _cfg_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Configuration columns with missing as "" and scaffold spellings unified (case, '-', '_' and spaces)."""
    scaffold = df["scaffold"].fillna("").astype(str).str.lower().str.replace(r"[\s_-]+", " ", regex=True).str.strip()
    return df.assign(
        reasoning_effort=df["reasoning_effort"].fillna(""),
        scaffold=scaffold,
        tools=df["tools"].fillna(""),
        shots=df["shots"].fillna(""),
    )


def _conflicts(df: pd.DataFrame, head: pd.DataFrame, conflict_pp: float) -> np.ndarray:
    """True where independent rows sharing the headline's configuration spread more than conflict_pp."""
    cfg = ["model_id", "benchmark_id", "reasoning_effort", "_budget", "scaffold", "tools", "shots"]
    ind = _cfg_frame(df[(df["_indep"] == 1) & (df["unit"] == "percent")])
    spread = ind.groupby(cfg)["value"].agg(lambda v: v.max() - v.min())
    keys = _cfg_frame(head)[cfg]
    idx = pd.MultiIndex.from_frame(keys)
    return (spread.reindex(idx).fillna(0.0) > conflict_pp).to_numpy()


def benchmark_table(
    catalog: list[Benchmark],
    registry: pd.DataFrame,
    cells: pd.DataFrame,
    scores: pd.DataFrame,
    aliases: dict[tuple[str, str], str],
) -> pd.DataFrame:
    """Catalog entries joined to their source registry rows (first alias wins), overrides applied, plus stats."""
    reg = {(r["source_id"], r["raw_benchmark"]): r for r in registry.to_dict("records")}
    best = cells.sort_values("pct_within", ascending=False, kind="mergesort").drop_duplicates("benchmark_id")
    best = best.set_index("benchmark_id")
    n_models = cells.groupby("benchmark_id")["model_id"].nunique()
    n_scores = scores.groupby("benchmark_id").size()
    srcs = scores.groupby("benchmark_id")["source_id"].agg(lambda s: "|".join(sorted(set(s))))
    last = scores.groupby("benchmark_id")["eval_date"].max()
    unit_mode = cells.groupby("benchmark_id")["unit"].agg(lambda s: s.mode().iloc[0])
    out = []
    for b in catalog:
        src, raw = next(((s, n) for s, names in b.aliases.items() for n in names if (s, n) in reg), (None, None))
        r = reg.get((src, raw), {})
        sup_raw = r.get("superseded_by")
        row = {
            "id": b.id,
            "name": b.name,
            "category": b.category,
            "curated": b.curated,
            "description": b.description or r.get("short_description"),
            "page_url": r.get("page_url"),
            "homepage": b.homepage or r.get("homepage"),
            "paper": b.paper or r.get("paper"),
            "creator": r.get("creator"),
            "domains": r.get("domains"),
            "unit": b.unit or r.get("unit") or unit_mode.get(b.id),
            "higher_is_better": b.higher_is_better
            if b.higher_is_better is not None
            else _bool(r.get("higher_is_better"), True),
            "chance": b.chance if b.chance is not None else _num(r.get("chance")),
            "ceiling": b.ceiling if b.ceiling is not None else _num(r.get("ceiling")),
            "release_date": r.get("release_date"),
            "superseded_by": b.superseded_by or (aliases.get((src, sup_raw)) if sup_raw else None),
            "in_composite": _bool(r.get("in_composite"), None),
            "frozen": b.frozen,
            "notes": b.notes,
            "sources": srcs.get(b.id),
            "n_models": int(n_models.get(b.id, 0)),
            "n_scores": int(n_scores.get(b.id, 0)),
            "frontier_value": best["value"].get(b.id),
            "frontier_model": best["model_id"].get(b.id),
            "last_eval_date": last.get(b.id),
        }
        out.append(row)
    return pd.DataFrame(out, columns=BENCHMARK_TABLE_COLUMNS).sort_values("id", kind="mergesort").reset_index(drop=True)


def model_table(models: pd.DataFrame, cells: pd.DataFrame) -> pd.DataFrame:
    """Canonical models with coverage counts (benchmarks scored, independent cells, sources)."""
    g = cells.groupby("model_id")
    stats = pd.DataFrame(
        {
            "n_benchmarks": g["benchmark_id"].nunique(),
            "n_independent": g["not_independent"].agg(lambda s: int((~s).sum())),
            "sources": g["source_id"].agg(lambda s: "|".join(sorted(set(s)))),
        }
    )
    out = models.merge(stats, left_on="model_id", right_index=True, how="left")
    out["n_benchmarks"] = out["n_benchmarks"].fillna(0).astype(int)
    out["n_independent"] = out["n_independent"].fillna(0).astype(int)
    return out.sort_values("model_id", kind="mergesort").reset_index(drop=True)


@dataclass
class Tables:
    """Everything one build produces (written to data/processed/ and exported to the site)."""

    scores: pd.DataFrame  # Resolved score rows (all reports, with model_id/benchmark_id).
    cells: pd.DataFrame
    models: pd.DataFrame
    benchmarks: pd.DataFrame
    resolution: pd.DataFrame
    unresolved: pd.DataFrame
    summary: dict
    usage: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(columns=USAGE_COLUMNS))


def load_scores(sources_dir: Path) -> pd.DataFrame:
    """All committed last-good source CSVs (data/sources/*.csv) concatenated."""
    frames = [read_scores(p) for p in sorted(sources_dir.glob("*.csv"))]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=SCORE_COLUMNS)


def build_tables(
    raw_scores: pd.DataFrame,
    bench_registry: pd.DataFrame,
    catalog: list[Benchmark],
    res: Resolution,
    conflict_pp: float,
) -> Tables:
    """Resolve ids onto scores, pick headline cells, build model/benchmark tables and the summary."""
    aliases = alias_index(catalog)
    scores = attach_ids(raw_scores, res.table, aliases)
    by_id = {b.id: b for b in catalog}
    # Pass 1: benchmark metadata (direction, chance, ceiling) for the headline step; pass 2 adds cell stats.
    meta = benchmark_table(catalog, bench_registry, pd.DataFrame(columns=CELL_COLUMNS), scores, aliases)
    cells = headline_cells(scores, meta[["id", "higher_is_better", "chance", "ceiling"]], conflict_pp)
    bench = benchmark_table(catalog, bench_registry, cells, scores, aliases)
    models = model_table(res.models, cells)
    scored = bench[bench["n_models"] > 0]
    summary = {
        "as_of": str(scores["source_as_of"].dropna().max()) if len(scores) else None,
        "n_scores": len(scores),
        "n_cells": len(cells),
        "n_models": int(cells["model_id"].nunique()),
        "n_benchmarks": len(scored),
        "n_benchmarks_catalog": len(bench),
        "n_sources": int(scores["source_id"].nunique()),
        "n_not_independent_cells": int(cells["not_independent"].sum()),
        "n_conflict_cells": int(cells["conflict"].sum()),
        "n_tie_broken_cells": int(cells["tie_broken"].sum()),
        "n_unresolved_names": len(res.unresolved),
        "resolution_methods": {k: int(v) for k, v in res.table["method"].value_counts().sort_index().items()},
        "categories": {k: int(v) for k, v in scored["category"].value_counts().sort_index().items()},
        "sources": {
            sid: {
                "rows": len(g),
                "as_of": str(g["source_as_of"].dropna().max()) if g["source_as_of"].notna().any() else None,
            }
            for sid, g in scores.groupby("source_id")
        },
        "uncurated_benchmarks": sorted(b for b in scored["id"] if not by_id[b].curated),
    }
    log.info(
        "merge: %d scores -> %d cells over %d models x %d benchmarks",
        len(scores),
        len(cells),
        summary["n_models"],
        summary["n_benchmarks"],
    )
    return Tables(scores, cells, models, bench, res.table, res.unresolved, summary)


USAGE_COLUMNS = ["model_id", "variant", "date", "total_tokens", "as_of"]


def model_usage(usage: pd.DataFrame, registry_ids: dict[tuple[str, str], str], used: set[str]) -> pd.DataFrame:
    """Daily OpenRouter tokens per canonical model that has scores (data/registry/openrouter_usage.csv).

    Usage is popularity on one API router, never quality. A permaslug maps to a model only through the
    resolver's registry map (exact OpenRouter /models id, no name matching); a ":free" style variant counts
    toward its base model ("a free version of the model with its own rate limits", openrouter.ai/docs/faq) but
    stays its own series (`variant` = permaslug): variants enter the top list on different days, so a daily sum
    would be a partial count that looks like a drop (review M4 #4). Days on which a variant was outside
    OpenRouter's published top list are absent, not zero.
    """
    if usage.empty:
        return pd.DataFrame(columns=USAGE_COLUMNS)
    mid = usage["model_permaslug"].map(lambda s: registry_ids.get(("openrouter", s.partition(":")[0])))
    out = usage.assign(model_id=mid)[mid.isin(used)]
    out = out.rename(columns={"model_permaslug": "variant"})
    out = out.groupby(["model_id", "variant", "date", "as_of"], as_index=False, sort=True)["total_tokens"].sum()
    log.info("usage: %d of %d permaslugs map to scored models", out.model_id.nunique(), usage.model_permaslug.nunique())
    return out[USAGE_COLUMNS]


def write_processed(t: Tables, out: Path) -> None:
    """Write the committed build outputs (deterministic: sorted rows, fixed float format, no timestamps)."""
    write_csv(t.usage, out / "usage.csv", sort_by=["model_id", "variant", "date"])
    write_csv(t.cells, out / "cells.csv", sort_by=["benchmark_id", "model_id"])
    write_csv(t.models, out / "models.csv", sort_by=["model_id"])
    write_csv(t.benchmarks, out / "benchmarks.csv", sort_by=["id"])
    write_csv(t.resolution, out / "resolution.csv", sort_by=["source_id", "raw_model"])
    write_csv(t.unresolved, out / "unresolved.csv", sort_by=["source_id", "raw_model"])
    write_json(t.summary, out / "summary.json")


def _num(v: object) -> float | None:
    try:
        f = float(v)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None
    return None if np.isnan(f) else f


def _bool(v: object, default: bool | None) -> bool | None:
    if isinstance(v, bool):
        return v
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return default
