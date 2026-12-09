"""Build the trimmed Epoch fixture zip from a real download (run manually when the format changes).

Usage:
    uv run python tests/fixtures/epoch/make_fixture.py data/raw/epoch/<date>/benchmark_data.zip \
        data/raw/epoch/<date>/benchmarks.json

Keeps the full benchmark_metadata.csv, the first rows of a representative set of benchmark CSVs
(Epoch-run, external, scale 0.01, Elo, minutes, scaffold column, skipped file, arXiv-sourced) plus
the matching model_metadata rows, so adapter tests exercise real column layouts offline. The
benchmarks.json registry is trimmed to the same benchmarks, without the long description fields.
"""

from __future__ import annotations

import csv
import io
import json
import sys
import zipfile
from pathlib import Path

KEEP = {  # file -> number of data rows to keep
    "gpqa_diamond.csv": 4,
    "hle_external.csv": 3,
    "aider_polyglot_external.csv": 3,
    "webdev_arena_external.csv": 3,
    "metr_time_horizons_external.csv": 3,
    "terminalbench_external.csv": 3,
    "live_bench_external.csv": 3,
    "forecastbench_external.csv": 2,
    "mmlu_external.csv": 3,
    # Added 2026-12-09 (M1 review): non-percentage units, configuration and uncertainty columns.
    "lmca_external.csv": 2,
    "lech_mazur_writing_external.csv": 2,
    "deepresearchbench_external.csv": 2,
    "exploitbench_external.csv": 4,
    "osworld_2_external.csv": 3,
    "apex_agents_external.csv": 2,
    "deepswe_external.csv": 2,
    "epoch_capabilities_index/eci_scores.csv": 3,
}


def head(text: str, n: int) -> tuple[str, list[str]]:
    """Return CSV text with header + first n rows, and the 'Model version' values kept."""
    rows = list(csv.reader(io.StringIO(text)))
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows(rows[: n + 1])
    idx = rows[0].index("Model version") if "Model version" in rows[0] else None
    return out.getvalue(), [r[idx] for r in rows[1 : n + 1]] if idx is not None else []


def main(src: str) -> None:
    dest = Path(__file__).parent / "benchmark_data.zip"
    kept_models: set[str] = set()
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zout:
        zout.writestr("README.md", zin.read("README.md"))
        zout.writestr("benchmark_metadata.csv", zin.read("benchmark_metadata.csv"))
        for name, n in KEEP.items():
            text, models = head(zin.read(name).decode("utf-8"), n)
            kept_models.update(models)
            zout.writestr(name, text)
        meta = list(csv.reader(io.StringIO(zin.read("model_metadata.csv").decode("utf-8"))))
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows([meta[0]] + [r for r in meta[1:] if r[0] in kept_models])
        zout.writestr("model_metadata.csv", out.getvalue())
    print(f"wrote {dest} ({dest.stat().st_size} bytes, {len(kept_models)} models)")


def trim_registry(src: str) -> None:
    """Keep registry entries whose id is a kept benchmark name or file stem; drop long markdown fields."""
    ids = {"eci", "GPQA diamond"} | {n.removesuffix(".csv").removesuffix("_external") for n in KEEP}
    reg = json.loads(Path(src).read_text(encoding="utf-8"))
    drop = ("description", "methodology", "external_review")
    out = {s: {k: v for k, v in e.items() if k not in drop} for s, e in reg.items() if e["id"] in ids}
    dest = Path(__file__).parent / "benchmarks.json"
    dest.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {dest} ({len(out)} entries)")


if __name__ == "__main__":
    main(sys.argv[1])
    if len(sys.argv) > 2:
        trim_registry(sys.argv[2])
