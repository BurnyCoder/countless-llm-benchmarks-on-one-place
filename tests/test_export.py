"""End-to-end build on the committed data: byte-identical across processes, matrix size budget, payload invariants.

Global context:
    The site and the refresh job rely on `llmbench build` being deterministic (a rebuild with unchanged inputs
    must produce no git diff) and on matrix.json staying small enough to load quickly (plan, M2 verification).
    Python randomises string hashing per process, so set/dict iteration order is a real nondeterminism risk:
    the two builds run in separate processes with different PYTHONHASHSEED values.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from llmbench.export_site import MATRIX_BUDGET_BYTES

REPO = Path(__file__).resolve().parents[1]


def _build(root: Path, seed: str) -> Path:
    """Copy committed inputs into `root` and run `llmbench build --force` there in a fresh process."""
    (root / "pyproject.toml").write_text("[project]\nname='tmp'\n", encoding="utf-8")
    shutil.copytree(REPO / "config", root / "config")
    for d in ("sources", "registry", "status"):
        shutil.copytree(REPO / "data" / d, root / "data" / d)
    env = {k: v for k, v in os.environ.items() if not k.startswith("LLMBENCH_")}
    env |= {"LLMBENCH_ROOT": str(root), "PYTHONHASHSEED": seed}
    code = "import sys; from llmbench.pipeline import main; sys.exit(main(['build', '--force']))"
    subprocess.run([sys.executable, "-c", code], env=env, check=True, capture_output=True)
    return root


def _outputs(root: Path) -> dict[str, bytes]:
    files = [*(root / "data" / "processed").rglob("*"), *(root / "site").rglob("*")]
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in files if p.is_file()}


@pytest.fixture(scope="module")
def builds(tmp_path_factory) -> tuple[Path, Path]:
    if not any((REPO / "data" / "sources").glob("*.csv")):
        pytest.skip("no committed source data")
    return _build(tmp_path_factory.mktemp("a"), "1"), _build(tmp_path_factory.mktemp("b"), "2")


def test_two_builds_are_byte_identical(builds):
    a, b = (_outputs(r) for r in builds)
    assert a.keys() == b.keys() and len(a) > 5
    assert [k for k in a if a[k] != b[k]] == []


def test_matrix_budget_and_alignment(builds):
    root = builds[0]
    path = root / "site" / "public" / "data" / "matrix.json"
    assert path.stat().st_size <= MATRIX_BUDGET_BYTES
    m = json.loads(path.read_text(encoding="utf-8"))
    cells = m["cells"]
    assert len({len(v) for v in cells.values()}) == 1  # Parallel arrays.
    assert max(cells["m"]) < len(m["models"]) and max(cells["b"]) < len(m["benchmarks"])
    csv = pd.read_csv(root / "data" / "processed" / "cells.csv")
    assert len(cells["v"]) == len(csv)
    i = len(csv) // 2  # Spot-check one cell round-trips: index decoding -> same model, benchmark, value.
    row = csv.sort_values(["benchmark_id", "model_id"], kind="mergesort").iloc[i]
    assert m["models"][cells["m"][i]][0] == row.model_id and m["benchmarks"][cells["b"][i]][0] == row.benchmark_id
    assert cells["v"][i] == pytest.approx(row.value, rel=1e-5)


def test_provenance_marks_exactly_one_headline_per_cell(builds):
    root = builds[0]
    n_cells = len(pd.read_csv(root / "data" / "processed" / "cells.csv"))
    heads = 0
    for p in (root / "site" / "public" / "data" / "provenance").glob("*.json"):
        doc = json.loads(p.read_text(encoding="utf-8"))
        heads += sum(r[doc["fields"].index("headline")] for r in doc["rows"])
    assert heads == n_cells


def test_usage_has_one_series_per_variant_with_null_gaps():
    from llmbench.export_site import _usage

    u = pd.DataFrame(
        {
            "model_id": "a/x",
            "variant": ["a/x-1", "a/x-1", "a/x-1:free"],
            "date": ["2026-12-01", "2026-12-03", "2026-12-02"],
            "total_tokens": [10, 30, 5],
            "as_of": "2026-12-09",
        }
    )
    u.attrs = {"start": "2026-12-01", "end": "2026-12-03"}
    out = _usage(u)
    assert [s["variant"] for s in out["series"]] == ["a/x-1", "a/x-1:free"]
    assert out["series"][0]["days"] == [["2026-12-01", 10], ["2026-12-02", None], ["2026-12-03", 30]]  # Never 0.
    assert (out["total_tokens"], out["days_reported"], out["n_days"]) == (45, 3, 3)
    assert "as of 2026-12-09" in out["citation"]


def test_attributions_are_the_distinct_lines_of_the_rows_shown():
    from llmbench.export_site import _attributions

    rows = pd.DataFrame(
        {
            "source_id": ["openrouter", "openrouter", "epoch", "epoch"],
            "attribution": ["OR, as of 2026-12-09; AA", "OR, as of 2026-12-09; AA", "Epoch AI", None],
            "license": ["CC BY 4.0"] * 4,
        }
    )
    assert _attributions(rows) == [
        {"source_id": "epoch", "attribution": "Epoch AI", "license": "CC BY 4.0"},
        {"source_id": "openrouter", "attribution": "OR, as of 2026-12-09; AA", "license": "CC BY 4.0"},
    ]


def test_source_citation_uses_the_date_of_the_data_shown():
    # Review M4 #9: the status file's as_of may differ from the last-good rows the site shows.
    from llmbench.export_site import _source_meta

    status = {"openrouter": {"id": "openrouter", "as_of": "2026-12-10", "attribution": "Source: OR, as of {as_of}"}}
    scores = pd.DataFrame({"source_id": ["openrouter"], "source_as_of": ["2026-12-09"]})
    (rec,) = _source_meta(status, scores)
    assert rec["as_of"] == "2026-12-09" and rec["attribution"] == "Source: OR, as of 2026-12-09"
    (rec,) = _source_meta(status, scores.iloc[:0])  # No rows shown: the status date is all there is.
    assert rec["attribution"] == "Source: OR, as of 2026-12-10"
