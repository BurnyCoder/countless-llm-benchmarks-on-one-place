"""Export build tables as JSON for the Astro site (generated files are gitignored; `llmbench build` recreates them).

Global context:
    The site is static. Astro prerenders one page per benchmark and per model from *build-time* JSON
    (site/src/data/gen/), while the interactive matrix and the provenance pop-ups load *runtime* JSON
    (site/public/data/) in the browser. Every number on the site comes from these files, so templates never
    contain literal numbers (plan "Numbers").

Local explanation:
    * matrix.json is columnar and dictionary-encoded (models/benchmarks as index lists, one array per field)
      to stay small; a test enforces the 1.5 MB budget from the plan.
    * provenance/<benchmark>.json lists every report behind every cell of that benchmark (lazy-loaded).
    * Output is deterministic: sorted inputs, rounded floats, sorted JSON keys, no wall-clock timestamps.
"""

from __future__ import annotations

import logging
import math
import shutil
from pathlib import Path

import pandas as pd

from llmbench.catalog import CATEGORIES
from llmbench.fileio import write_json
from llmbench.merge import Tables
from llmbench.sources.openrouter import USAGE_CITATION

log = logging.getLogger(__name__)

MATRIX_BUDGET_BYTES = 1_500_000  # Plan: matrix.json <= 1.5 MB so the page loads quickly on slow links.
FLAG_NOT_INDEPENDENT, FLAG_CONFLICT, FLAG_MULTI, FLAG_TIE_BROKEN = 1, 2, 4, 8
PROVENANCE_FIELDS = [
    "model_id",
    "value",
    "stderr",
    "ci_low",
    "ci_high",
    "run_by",
    "evaluator",
    "source_id",
    "reasoning_effort",
    "scaffold",
    "tools",
    "shots",
    "eval_date",
    "source_url",
    "license",
    "verified",
    "raw_model",
    "score_id",
]


def clean(v: object) -> object:
    """JSON-safe scalar: NaN/NaT/None -> None, numpy scalars -> Python, floats rounded to 6 significant digits."""
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NaT:
        return None
    if hasattr(v, "item"):  # numpy scalar
        v = v.item()
    if isinstance(v, float):
        return float(f"{v:.6g}")
    return v


def _records(df: pd.DataFrame, cols: list[str]) -> list[dict]:
    return [{c: clean(r[c]) for c in cols} for r in df[cols].to_dict("records")]


def _source_meta(status: dict[str, dict], scores: pd.DataFrame) -> list[dict]:
    """Per-source licence/attribution/status for the /sources page and the Attribution component.

    `as_of` is the date of the data the site shows (its rows' source_as_of), so a source's citation line names the
    same date as the row-level ones on the same page; the fetch status date can differ (review M4 #9)."""
    shown = scores.dropna(subset=["source_as_of"]).groupby("source_id")["source_as_of"].max().astype(str)
    keys = (
        "id",
        "name",
        "homepage",
        "data_url",
        "terms_url",
        "license",
        "tier",
        "cadence",
        "redistribute",
        "status",
        "last_success",
        "last_attempt",
        "as_of",
        "rows",
        "n_models",
        "n_benchmarks",
        "error",
    )
    out = []
    for _sid, st in sorted(status.items()):
        rec = {k: clean(st.get(k)) for k in keys}
        rec["as_of"] = shown.get(_sid) or rec["as_of"]
        rec["attribution"] = (st.get("attribution") or "").replace("{as_of}", rec["as_of"] or "unknown date")
        out.append(rec)
    return out


def _attributions(rows: pd.DataFrame) -> list[dict]:
    """Distinct citation lines of the score rows a page shows (CC BY 4.0 s.3(a): credit as the source asks).

    Row-level, not source-level: an OpenRouter page showing Artificial Analysis indices must credit Artificial
    Analysis, and an Epoch row copied from a paper names that paper's origin and licence."""
    cols = ["source_id", "attribution", "license"]
    d = rows[cols].dropna(subset=["attribution"]).drop_duplicates().sort_values(cols, kind="mergesort")
    return _records(d, cols)


def _usage(u: pd.DataFrame) -> dict | None:
    """A model's OpenRouter token series, one per API variant, over the whole published window; absent days are
    null, never 0. The total sums only published days, so it is a lower bound on the window's usage."""
    if u.empty:
        return None
    as_of = str(u["as_of"].iloc[0])
    days = pd.date_range(u.attrs["start"], u.attrs["end"], freq="D").strftime("%Y-%m-%d")
    series = []
    for variant, g in u.groupby("variant", sort=True):
        by_day = dict(zip(g["date"], g["total_tokens"], strict=True))
        series.append({"variant": variant, "days": [[d, clean(by_day.get(d))] for d in days]})
    return {
        "as_of": as_of,
        "citation": USAGE_CITATION.replace("{as_of}", as_of),
        "total_tokens": int(u["total_tokens"].sum()),
        "start": days[0],
        "end": days[-1],
        "n_days": len(days),
        "days_reported": int(u["date"].nunique()),
        "series": series,
    }


def matrix_payload(t: Tables) -> dict:
    """Columnar matrix: index lists for models/benchmarks/sources/efforts plus parallel cell arrays."""
    cells = t.cells.sort_values(["benchmark_id", "model_id"], kind="mergesort")
    bench = t.benchmarks[t.benchmarks["n_models"] > 0]
    models = t.models[t.models["model_id"].isin(cells["model_id"])]
    m_idx = {m: i for i, m in enumerate(models["model_id"])}
    b_idx = {b: i for i, b in enumerate(bench["id"])}
    sources = sorted(cells["source_id"].unique())
    efforts = sorted(cells["reasoning_effort"].dropna().unique())
    flags = (
        cells["not_independent"].astype(int) * FLAG_NOT_INDEPENDENT
        + cells["conflict"].astype(int) * FLAG_CONFLICT
        + (cells["n_reports"] > 1).astype(int) * FLAG_MULTI
        + cells["tie_broken"].astype(int) * FLAG_TIE_BROKEN
    )
    return {
        "models": [
            [
                clean(r.model_id),
                clean(r.name),
                clean(r.org_name),
                clean(r.release_date),
                clean(r.open_weights),  # True / False / None (accessibility not stated).
                int(r.n_benchmarks),
            ]
            for r in models.itertuples()
        ],
        "benchmarks": [
            [clean(r.id), clean(r.name), clean(r.category), clean(r.unit), bool(r.higher_is_better), int(r.n_models)]
            for r in bench.itertuples()
        ],
        "sources": sources,
        "efforts": efforts,
        "categories": CATEGORIES,
        "flags": {
            "not_independent": FLAG_NOT_INDEPENDENT,
            "conflict": FLAG_CONFLICT,
            "multi": FLAG_MULTI,
            "tie_broken": FLAG_TIE_BROKEN,
        },
        "cells": {
            "m": [m_idx[m] for m in cells["model_id"]],
            "b": [b_idx[b] for b in cells["benchmark_id"]],
            "v": [clean(v) for v in cells["value"]],
            "p": [clean(v) for v in cells["pct_within"]],
            "f": [int(f) for f in flags],
            "s": [sources.index(s) for s in cells["source_id"]],
            "e": [efforts.index(e) if isinstance(e, str) else None for e in cells["reasoning_effort"]],
        },
        "as_of": t.summary.get("as_of"),
    }


def export(t: Tables, status: dict[str, dict], method: dict, gen_dir: Path, public_dir: Path) -> dict[str, int]:
    """Write build-time (gen_dir) and runtime (public_dir) JSON; returns file sizes for logging/tests.

    `method` holds the settings the About page explains (conflict threshold, staleness, effort order), so the
    site never hard-codes them.
    """
    mt = t.models.set_index("model_id")
    bench_meta = t.benchmarks.set_index("id")
    cells = t.cells.assign(  # Model facts the benchmark page needs (names, frontier-over-time x axis).
        model_name=t.cells["model_id"].map(mt["name"]),
        org_name=t.cells["model_id"].map(mt["org_name"]),
        release_date=t.cells["model_id"].map(mt["release_date"]),
    )
    cell_cols = [
        "model_id",
        "model_name",
        "org_name",
        "release_date",
        "value",
        "stderr",
        "ci_low",
        "ci_high",
        "run_by",
        "source_id",
        "reasoning_effort",
        "scaffold",
        "tools",
        "shots",
        "eval_date",
        "n_reports",
        "not_independent",
        "conflict",
        "tie_broken",
        "pct_within",
        "headroom_frac",
    ]

    benchmarks = []
    for b in _records(t.benchmarks, list(t.benchmarks.columns)):
        sub = cells[cells["benchmark_id"] == b["id"]]
        sub = sub.sort_values(["pct_within", "model_id"], ascending=[False, True], kind="mergesort")
        shown = t.scores[t.scores["score_id"].isin(sub["score_id"])]
        benchmarks.append(b | {"leaderboard": _records(sub, cell_cols), "attributions": _attributions(shown)})

    models = []
    model_cols = [
        "benchmark_id",
        "value",
        "unit",
        "stderr",
        "run_by",
        "source_id",
        "reasoning_effort",
        "scaffold",
        "tools",
        "shots",
        "eval_date",
        "n_reports",
        "not_independent",
        "conflict",
        "tie_broken",
        "pct_within",
    ]
    usage = t.usage.groupby("model_id", sort=False) if not t.usage.empty else None
    window = (t.usage["date"].min(), t.usage["date"].max()) if usage is not None else None
    for m in _records(t.models, list(t.models.columns)):
        sub = t.cells[t.cells["model_id"] == m["model_id"]].sort_values("benchmark_id", kind="mergesort")
        u = usage.get_group(m["model_id"]) if usage is not None and m["model_id"] in usage.groups else None
        if u is not None:
            u = u.copy()
            u.attrs = {"start": window[0], "end": window[1]}
        rows = _records(sub, model_cols)
        for r in rows:
            r["benchmark_name"] = clean(bench_meta["name"].get(r["benchmark_id"]))
            r["category"] = clean(bench_meta["category"].get(r["benchmark_id"]))
        org, _, slug = m["model_id"].partition("/")
        shown = t.scores[t.scores["score_id"].isin(sub["score_id"])]
        extra = {"attributions": _attributions(shown), "usage": _usage(u) if u is not None else None}
        models.append(m | {"org_slug": org, "slug": slug, "cells": rows} | extra)

    write_json(benchmarks, gen_dir / "benchmarks.json", compact=True)
    write_json(models, gen_dir / "models.json", compact=True)
    write_json(_source_meta(status, t.scores), gen_dir / "sources.json")
    write_json(t.summary | {"category_labels": CATEGORIES, "method": method}, gen_dir / "summary.json")

    write_json(matrix_payload(t), public_dir / "matrix.json", compact=True)
    prov_dir = public_dir / "provenance"
    shutil.rmtree(prov_dir, ignore_errors=True)  # Drop files of benchmarks that no longer exist.
    headline = set(t.cells["score_id"])
    for bid, g in t.scores.groupby("benchmark_id", sort=True):
        g = g.sort_values(["model_id", "score_id"], kind="mergesort")
        rows = [[clean(r[c]) for c in PROVENANCE_FIELDS] + [r["score_id"] in headline] for r in g.to_dict("records")]
        write_json({"fields": [*PROVENANCE_FIELDS, "headline"], "rows": rows}, prov_dir / f"{bid}.json", compact=True)
    sizes = {
        p.name: p.stat().st_size
        for p in (public_dir / "matrix.json", gen_dir / "benchmarks.json", gen_dir / "models.json")
    }
    log.info("export: %s", ", ".join(f"{k}={v / 1e6:.2f} MB" for k, v in sizes.items()))
    if sizes["matrix.json"] > MATRIX_BUDGET_BYTES:
        log.warning("export: matrix.json is over the %d-byte budget", MATRIX_BUDGET_BYTES)
    return sizes
