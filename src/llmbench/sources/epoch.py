"""Epoch AI Benchmarking Hub adapter (the backbone source: ~90 benchmarks, CC BY 4.0).

Global context:
    Epoch publishes one zip with a CSV per benchmark, `benchmark_metadata.csv` (score column,
    scale, random baseline, ceiling, superseded_by per benchmark), `model_metadata.csv`
    (curated model groups, release dates, organisations) and the Epoch Capabilities Index.
    Files without the `_external` suffix are evaluations Epoch ran itself (independent,
    "third_party"); `*_external.csv` files are mirrors of official leaderboards whose rows keep
    their upstream licence ("This hub also includes data sourced from external projects, which
    retains its original licensing" - https://epoch.ai/benchmarks/use-this-data).
    Verified structure: download of 2026-12-08 (see reports/state-of-the-art-review.md §2).

Local explanation:
    * Score column and scale come from benchmark_metadata.csv. Some benchmarks have an empty
      `source_file` there, so `OVERRIDES` maps those files explicitly (checked by hand against the
      CSV headers); a few files need a non-percent unit (Elo, minutes, raw scores).
    * Percent values: fraction = raw x scale, value = fraction x 100. Other units keep the raw value.
    * Fail closed (reports/reviews/2026-12-09-m1-review.md): a mapped file that lost its score or
      `Model version` column, has percent values outside [0, 100], or holds fractions in a 0-100 file makes
      parse() raise, so the whole source keeps its last-good data. A file with no benchmarks.json entry, or
      one Epoch flags as non-percentage without a FileSpec giving its unit, is skipped and listed in
      `self.notes` (copied into data/status/sources.json): never guessed.
    * Configuration columns (shots, tools, scaffold, reasoning) are read into their own fields, because rows
      that differ only there are different measurements (0-shot vs 3-shot), not conflicting ones.
"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import logging
import re
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pandas as pd

from llmbench.http import Http
from llmbench.naming import EFFORTS, label_effort, parse_model_name, pick_effort
from llmbench.provenance import classify_run_by, host_of, is_permissive
from llmbench.schema import BENCHMARK_COLUMNS, ID_FIELDS, MODEL_COLUMNS
from llmbench.sources.base import SourceAdapter, finalize_rows, now_iso, register

log = logging.getLogger(__name__)

SITE = "https://epoch.ai"
ZIP_URL = f"{SITE}/data/benchmark_data.zip"
ZIP_NAME = "benchmark_data.zip"
# Benchmark registry behind https://epoch.ai/benchmarks/search (titles, short descriptions, links, domains);
# it sits under /data/ like the zip, whose README licenses Epoch's data under CC BY 4.0.
REGISTRY_URL = f"{SITE}/data/benchmarks.json"
REGISTRY_NAME = "benchmarks.json"
ECI_FILE = "epoch_capabilities_index/eci_scores.csv"
ECI_BENCHMARK = "Epoch Capabilities Index"
ECI_PAGE = f"{SITE}/eci"  # /benchmarks/eci 301-redirects here (checked 2026-12-08).


@dataclass(frozen=True)
class FileSpec:
    """How to read one benchmark CSV: Epoch benchmark name, score column, scale and unit."""

    benchmark: str
    score_col: str
    scale: float | None = None  # None => take `scale` from benchmark_metadata.csv.
    unit: str = "percent"


# Files whose benchmark_metadata row lacks source_file/score_column, or whose metadata column is not the
# headline metric. Each entry was checked against the file header on 2026-12-08.
OVERRIDES: dict[str, FileSpec] = {
    "swe_bench_verified.csv": FileSpec("SWE-Bench verified", "Best score (across scorers)"),
    "frontiermath_erdos.csv": FileSpec("FrontierMath-Erdos", "Best score (across scorers)"),
    "spireclimb_sts1_a20_heart.csv": FileSpec(
        "SpireClimb (Slay the Spire 1, Ascension 20 Heart)", "Best score (across scorers)"
    ),
    "spireclimb_sts2_a10.csv": FileSpec("SpireClimb (Slay the Spire 2, Ascension 10)", "Best score (across scorers)"),
    "gdp_pdf_external.csv": FileSpec("GDP.pdf", "GDP.pdf score"),
    "cursorbench_external.csv": FileSpec("CursorBench", "Score"),
    "scicode_external.csv": FileSpec("SciCode", "Score"),
    "gbaeval_external.csv": FileSpec("GBAEval", "Overall score"),
    "webdev_arena_external.csv": FileSpec("WebDev Arena", "Arena Score", unit="elo"),
    "video_mme_external.csv": FileSpec("VideoMME", "Overall (no subtitles)"),
    "bool_q_external.csv": FileSpec("BoolQ", "Score"),
    "common_sense_qa_2_external.csv": FileSpec("CSQA2", "Score"),
    # Epoch flags these three as non-percentage (benchmarks.json `non_percentage_score`), so they keep their own
    # scale; the unit wording follows each registry entry's methodology text (checked 2026-12-09).
    "lech_mazur_writing_external.csv": FileSpec("Lech Mazur Writing", "Mean score", unit="score"),  # 0-10 rating.
    "lmca_external.csv": FileSpec("LMCA", "Score", unit="score"),  # Pearson r with expert ratings, x 100.
    "deepresearchbench_external.csv": FileSpec("DeepResearch Bench", "Average score", unit="score"),  # 0-1.
    "live_bench_external.csv": FileSpec("LiveBench", "Global average", scale=0.01),  # Stored as 0-100.
    "science_qa_external.csv": FileSpec("ScienceQA", "Score"),
    "hle_external.csv": FileSpec("HLE", "Accuracy"),
    "algotune_external.csv": FileSpec("AlgoTune", "Score", unit="score"),  # Speed-up factor, not a fraction.
    "ale_bench_external.csv": FileSpec("ALE-Bench", "Performance", unit="score"),  # Contest performance rating.
    "critpt_external.csv": FileSpec("CritPt", "Accuracy"),
    "vending_bench_2_external.csv": FileSpec("Vending-Bench 2", "Score", unit="score"),  # Final money balance (USD).
    "deepswe_external.csv": FileSpec("DeepSWE", "Pass@1"),
    "blueprint_bench_2_external.csv": FileSpec("Blueprint-Bench 2", "Score"),
    "mindcube_external.csv": FileSpec("MindCube", "Overall score"),
    "spatialviz_bench_external.csv": FileSpec("SpatialViz-Bench", "Overall score"),
    "enigma_eval_external.csv": FileSpec("EnigmaEval", "Accuracy"),
    # Metadata points METR at `average_score` (used inside ECI); users read METR as a 50% time horizon in minutes.
    "metr_time_horizons_external.csv": FileSpec("METR Time Horizons", "Time horizon", unit="minutes"),
}
# Forecasting scores whose direction/scale could not be verified from the file alone: skipped, not guessed.
SKIP: dict[str, str] = {
    "forecastbench_external.csv": "ForecastBench 'Overall score' semantics (Brier-derived) not verified",
    "btf3_external.csv": "BTF-3 'Pooled score' is a Brier-type score (lower is better); not yet modelled",
}
# Uncertainty columns, checked against the 2026-12-08 download. Most are in the score column's own unit and are
# scaled like the score; APEX-Agents states its SE in percent points (5.3 next to a score of 0.524).
STDERR_COLS = ("stderr", "Accuracy Standard Error", "Accuracy SE", "Average Standard error")
STDERR_PP_COLS = ("Pass@1 Standard Error",)
CI_COLS = (
    ("95% CI Low", "95% CI High"),
    ("CI_low", "CI_high"),
    ("CI Lower Bound", "CI Upper Bound"),
    ("Pooled 95% CI low", "Pooled 95% CI high"),
)
CI_HALF_COLS = ("95% CI half-width", "Score 95% CI (±)")  # DeepSWE (fraction), LMCA (score units).
# A percent SE below 0.1 pp would need > 250,000 independent items at p = 0.5 (SE = sqrt(p(1-p)/n)); WeirdML's
# "Accuracy SE" (0.001-0.03 pp, 11 tasks) is far below that and undocumented upstream, so such values are dropped.
MIN_STDERR_PP = 0.1
SOURCE_COLS = ("Source link", "Source Link", "Source", "Source link (site from table)")
# Evaluation dates. "Last updated" (WebDev Arena, GDP.pdf) is a leaderboard snapshot date: kept in `extra` only.
DATE_COLS = ("Started at", "Run date", "Graded at", "Date of evaluation", "Evaluation date", "Date added", "Date")
# Epoch names runs of a modified system with a suffix, e.g. "claude-fable-5-fallback_max" = "Claude Fable 5 (with
# fallback, max)"; label them so they are neither the headline by accident nor a "conflict" with the plain model.
_VARIANTS = {"-fallback": "with fallback"}
SCAFFOLD_COLS = ("Agent", "Harness", "Edit format", "Scaffold")  # Aider's edit format (diff/whole) is a harness.
FLAG_SCAFFOLDS = {"Autonudge": "AutoNudge"}  # ExploitBench marks AutoNudge runs with a True column.
EFFORT_COLS = ("Reasoning effort", "Reasoning level", "Reasoning")
EFFORT_ALIASES = {"enabled": "thinking"}  # OSWorld 2.0 "Reasoning: enabled" states thinking without a level.
SHOTS_COLS = ("Shots",)
TOOLS_COLS = ("Tools", "Tool setting")  # GeoBench (None / Search), OSWorld 2.0 (standard / batch tool).
VERSION_COLS = ("LiveBench Version", "METR version")
# What identifies a row that has no Airtable id. A fixed list, so an added upstream column leaves ids unchanged.
KEY_COLS = (
    "Model version",
    "Name",
    *SCAFFOLD_COLS,
    *FLAG_SCAFFOLDS,
    *EFFORT_COLS,
    *SHOTS_COLS,
    *TOOLS_COLS,
    *VERSION_COLS,
    *SOURCE_COLS,
    *DATE_COLS,
)
_SPECIFIC = set(EFFORTS) - {"unknown", "thinking"}  # Explicit effort levels.
MAX_MEMBER_BYTES = 50 * 1024 * 1024  # The largest CSV in the 2026-12-08 zip is under 1 MB; refuse zip bombs.
NO_ENTRY = "no entry in benchmarks.json"


def _first(row: dict, cols: tuple[str, ...], startswith: str = "") -> str | None:
    """First non-empty value among cols (optionally requiring a prefix such as 'http')."""
    for c in cols:
        v = str(row.get(c) or "").strip()
        if v and v.startswith(startswith):
            return v
    return None


def _num(v: str | None) -> float | None:
    """Parse a numeric string; empty or non-numeric -> None."""
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


# Epoch registry `evaluator` -> default run_by for mirrored rows whose link (if any) names no known evaluator.
# "model-developer" pages compile numbers from papers that also report other labs' models, so they stay unknown.
EVALUATOR_RUN_BY = {"benchmark-creator": "maintainer", "epoch-ai": "third_party"}


def _default_run_by(entry: dict) -> str:
    """Default run_by for a mirrored benchmark from its registry entry (unknown when the registry is silent)."""
    home = entry.get("homepage_link")
    if entry.get("evaluator") != "model-developer" and classify_run_by(home, "") == "third_party":
        return "third_party"  # The leaderboard is hosted and run by an independent evaluator (CritPt, SciCode: AA).
    return EVALUATOR_RUN_BY.get(entry.get("evaluator") or "", "unknown")


def _entry_for(by_id: dict, name: str, fname: str) -> dict:
    """Registry entry of a file: id == benchmark name (Epoch-run) or the file stem (external mirrors)."""
    return by_id.get(name) or by_id.get(fname.removesuffix(".csv").removesuffix("_external")) or {}


def _variant(model_version: str) -> str | None:
    """Scaffold label for a modified-system run named by suffix (see _VARIANTS), else None."""
    base = model_version.split("_")[0].lower()
    return next((label for suffix, label in _VARIANTS.items() if base.endswith(suffix)), None)


def _domains(v: object) -> list[str]:
    """Registry `domains` arrive as a Python-list string ("['Science']"), a list, or nothing."""
    if isinstance(v, str):
        try:
            v = ast.literal_eval(v)  # Safe literal parser, not eval.
        except ValueError, SyntaxError:
            v = [v]
    return [str(d) for d in v] if isinstance(v, list) else []


def _content_key(rec: dict) -> str:
    """Key for a raw record without an id: SHA-1 of its KEY_COLS values (an absent column counts as empty)."""
    parts = [str(rec.get(c) or "").strip() for c in KEY_COLS]
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:16]  # \x1f = unit separator.


def _upstream_id(rec: dict) -> str | None:
    """Epoch's Airtable record id; most files call the column `id`, some `ID`."""
    return rec.get("id") or rec.get("ID") or None


def _record_digest(rec: dict) -> str:
    """SHA-1 of a record's non-empty fields: the same for the same measurement whatever its row position, and
    unchanged when upstream adds an empty column. Disambiguates different records that share a content key."""
    filled = {k: str(v).strip() for k, v in rec.items() if str(v or "").strip()}
    return hashlib.sha1(json.dumps(filled, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]


def _shots(v: str | None) -> str | None:
    """Normalise a shot setting: "0-shot", "0\\n", " 5 " -> "0", "5"; words such as "few" are kept."""
    return re.sub(r"\s*-?\s*shots?$", "", (v or "").strip().lower()) or None


def _tools(v: str | None) -> str | None:
    """Normalise a tool setting to lowercase; "batch tool" and "batched tool" are one OSWorld 2.0 setting."""
    return re.sub(r"^batch(?:ed)? tools?$", "batched tool", (v or "").strip().lower()) or None


def _page_url(entry: dict) -> str | None:
    """Absolute URL of Epoch's page for a registry entry (its page_url, else /benchmarks/<slug>)."""
    page = entry.get("page_url") or (f"/benchmarks/{entry['slug']}" if entry.get("slug") else None)
    return f"{SITE}{page}" if page else None


def _skip_reason(entry: dict, spec: FileSpec) -> str | None:
    """Why a mapped file must not be ingested, or None. Applied identically to scores and the registry."""
    if not entry:
        return NO_ENTRY  # run_by, links and titles all come from this entry.
    if entry.get("non_percentage_score") and spec.unit == "percent":
        return "Epoch flags a non-percentage score; needs a FileSpec stating its unit"
    return None


def _log_hidden_settings(df: pd.DataFrame) -> None:
    """Count groups of rows that share every ID field yet differ in value: a setting upstream does not expose.

    Merge flags the affected headlines as tie_broken; this log line says how many there are at the source.
    """
    keys = df[list(ID_FIELDS)].astype(object).fillna("")  # Object first: pass_k is float, "" is not.
    spread = df["value"].groupby([keys[c] for c in ID_FIELDS]).agg(lambda v: v.max() - v.min())
    if n := int((spread > 0.1).sum()):
        log.warning("epoch: %d group(s) of rows share all ID fields but differ by > 0.1 in value", n)


def _read(z: zipfile.ZipFile, name: str) -> pd.DataFrame:
    """Read one CSV from the zip with every column as string and blanks kept as ''; refuse oversized members."""
    size = z.getinfo(name).file_size  # Uncompressed size from the zip directory, checked before decompressing.
    if size > MAX_MEMBER_BYTES:
        raise ValueError(f"epoch: zip member {name} too large ({size} bytes > {MAX_MEMBER_BYTES})")
    return pd.read_csv(io.BytesIO(z.read(name)), dtype=str, keep_default_na=False)


@register
class EpochAdapter(SourceAdapter):
    id = "epoch"
    name = "Epoch AI Benchmarking Hub"
    homepage = "https://epoch.ai/benchmarks"
    data_url = ZIP_URL
    terms_url = "https://epoch.ai/benchmarks/use-this-data"
    license = "CC-BY-4.0"
    attribution = "Epoch AI, 'Capabilities & benchmarking', https://epoch.ai/benchmarks (CC BY 4.0), as of {as_of}"
    tier = "A"
    cadence = "daily"
    default_run_by = "third_party"
    redistribute = True

    def fetch(self, raw_dir: Path, http: Http) -> None:
        http.download(ZIP_URL, raw_dir / ZIP_NAME)
        http.download(REGISTRY_URL, raw_dir / REGISTRY_NAME)

    # ------------------------------------------------------------------ parsing helpers
    @staticmethod
    def _specs(meta: pd.DataFrame) -> tuple[dict[str, FileSpec], dict[str, dict]]:
        """Build file -> FileSpec from metadata plus OVERRIDES; also return metadata keyed by benchmark name."""
        by_name = {r["benchmark"]: r for r in meta.to_dict("records")}
        specs: dict[str, FileSpec] = {}
        for r in by_name.values():
            if r["source_file"] and r["score_column"]:
                specs[r["source_file"]] = FileSpec(r["benchmark"], r["score_column"], float(r["scale"] or 1.0))
        for fname, spec in OVERRIDES.items():
            scale = spec.scale
            if scale is None:  # Fall back to the metadata scale of the named benchmark.
                scale = float(by_name.get(spec.benchmark, {}).get("scale") or 1.0)
            specs[fname] = FileSpec(spec.benchmark, spec.score_col, scale, spec.unit)
        return specs, by_name

    @staticmethod
    def _registry(raw_dir: Path) -> dict[str, dict]:
        """benchmarks.json entries keyed by registry id. Required: without it every mirrored row loses run_by."""
        path = raw_dir / REGISTRY_NAME
        if not path.is_file():
            raise FileNotFoundError(f"epoch: {path} missing (fetch() downloads it next to the zip)")
        return {e.get("id"): e for e in json.loads(path.read_text(encoding="utf-8")).values()}

    @staticmethod
    def _models(z: zipfile.ZipFile) -> dict[str, dict]:
        """model_metadata.csv keyed by the stripped model_version ('Llama-2-70b-hf ' has a trailing space).

        Duplicate keys are logged; the last row wins, as before, but no longer silently.
        """
        out: dict[str, dict] = {}
        dupes: set[str] = set()
        for r in _read(z, "model_metadata.csv").to_dict("records"):
            key = r["model_version"].strip()
            if key in out and key:  # Blank rows are not models; parse() never looks them up.
                dupes.add(key)
            out[key] = r
        if dupes:
            log.warning("epoch: model_metadata.csv has duplicate key(s), last row used: %s", sorted(dupes)[:10])
        return out

    @staticmethod
    def _as_of(z: zipfile.ZipFile) -> str:
        """Snapshot date of the zip = newest member timestamp (deterministic for a given download)."""
        newest = max(info.date_time for info in z.infolist())
        return datetime(*newest).date().isoformat()

    def _file_rows(
        self, fname: str, df: pd.DataFrame, spec: FileSpec, models: dict[str, dict], entry: dict
    ) -> list[dict]:
        """Convert one benchmark CSV into adapter row dicts; raise ValueError when the file fails a sanity check."""
        for col, what in ((spec.score_col, "score column"), ("Model version", "column")):
            if col not in df.columns:  # Before: every row became "no score" and the benchmark silently vanished.
                raise ValueError(f"epoch: {fname}: {what} {col!r} missing (upstream format change)")
        external = fname.endswith("_external.csv")
        factor = (spec.scale or 1.0) * 100.0 if spec.unit == "percent" else 1.0  # fraction -> percent.
        records = df.to_dict("records")
        # Linkless rows point to where the scores came from (external: the registry's homepage link, which for
        # "model-developer" pages is the paper or leaderboard the numbers were compiled from), else Epoch's page.
        fallback_url = (entry.get("homepage_link") if external else None) or _page_url(entry) or self.homepage
        # Upstream key for rows without their own link: the file's host, but only if the file cites exactly
        # one host (a single-leaderboard mirror); mixed files keep the file stem, never a guessed host.
        hosts = {host_of(_first(r, SOURCE_COLS, startswith="http")) for r in records} - {None, ""}
        file_upstream = next(iter(hosts)) if len(hosts) == 1 else fname.removesuffix(".csv")
        default_run_by = _default_run_by(entry)
        default_evaluator = {
            "maintainer": "benchmark maintainer (via Epoch AI)",
            "third_party": host_of(entry.get("homepage_link")) or "independent evaluator (via Epoch AI)",
        }.get(default_run_by, "not stated (via Epoch AI)")
        rows: list[dict] = []
        raw_values: list[float] = []
        # Content key -> digests of the distinct scored records without an upstream id that share it.
        variants: dict[str, set[str]] = {}
        for rec in records:
            if _num(rec.get(spec.score_col)) is not None and rec.get("Model version") and not _upstream_id(rec):
                variants.setdefault(_content_key(rec), set()).add(_record_digest(rec))
        no_model = disagree = implausible = 0
        for rec in records:
            raw_value = _num(rec.get(spec.score_col))
            if raw_value is None:
                continue  # No score -> no row (missing stays missing).
            if not rec.get("Model version"):
                no_model += 1  # A score we cannot attribute to a model; counted and logged below.
                continue
            raw_values.append(raw_value)
            value = raw_value * factor
            stderr = _num(_first(rec, STDERR_COLS))
            if stderr is not None:
                stderr *= factor
            elif spec.unit == "percent":
                stderr = _num(_first(rec, STDERR_PP_COLS))  # Already in percent points.
            if stderr is not None and spec.unit == "percent" and stderr < MIN_STDERR_PP and 0 < value < 100:
                implausible += 1  # An SE of 0 at a score of 0% or 100% is possible; elsewhere it is not.
                stderr = None
            ci_low = ci_high = None
            for lo_col, hi_col in CI_COLS:
                if rec.get(lo_col) not in (None, "") and rec.get(hi_col) not in (None, ""):
                    ci_low, ci_high = _num(rec[lo_col]), _num(rec[hi_col])
                    break
            if ci_low is None and (half := _num(_first(rec, CI_HALF_COLS))) is not None:
                ci_low, ci_high = raw_value - half, raw_value + half  # Symmetric 95% CI in the raw unit.
            model_version = rec["Model version"].strip()
            parsed = parse_model_name(model_version)
            meta = models.get(model_version, {})
            effort_col = (_first(rec, EFFORT_COLS) or "").lower()
            effort_col = EFFORT_ALIASES.get(effort_col, effort_col)
            label = rec.get("Name") or meta.get("display_name")
            from_label = label_effort(label)
            if parsed.effort in _SPECIFIC and from_label in _SPECIFIC and parsed.effort != from_label:
                disagree += 1  # "claude-opus-5_max" labelled "(High)": the version suffix wins, but it is logged.
            # Effort column, then the model-version suffix, then the label; an explicit level beats "thinking"
            # (e.g. "claude-opus-4-6_120K" is only "thinking" but its label "Claude Opus 4.6 (120K, Max)" says max).
            effort = pick_effort(effort_col if effort_col in EFFORTS else None, parsed.effort, from_label)
            src_link = _first(rec, SOURCE_COLS, startswith="http")
            flags = [name for col, name in FLAG_SCAFFOLDS.items() if str(rec.get(col) or "").strip().lower() == "true"]
            scaffold = " + ".join(filter(None, [_first(rec, SCAFFOLD_COLS), *flags])) or _variant(model_version)
            # Airtable id when present (an id seen twice stays one score_id, so a conflicting copy reaches the
            # gate); otherwise a key from fixed columns. When *different* records share that key, each gets its
            # own digest as a suffix, never a position, so reordered upstream rows keep their ids (PR #3 review).
            row_key = _upstream_id(rec)
            if not row_key:
                row_key = _content_key(rec)
                if len(variants[row_key]) > 1:
                    row_key += "#" + _record_digest(rec)
            if external:
                run_by = classify_run_by(src_link, default=default_run_by)
                evaluator = host_of(src_link) or default_evaluator
                licence = "upstream terms (compiled by Epoch AI under CC-BY-4.0)"
                attribution = f"{evaluator}, compiled by Epoch AI Benchmarking Hub (https://epoch.ai/benchmarks)"
            else:
                run_by, evaluator, licence, attribution = "third_party", "Epoch AI", self.license, self.attribution
            rows.append(
                {
                    "raw_model": model_version,
                    "raw_benchmark": spec.benchmark,
                    "value": value,
                    "unit": spec.unit,
                    "stderr": stderr,  # Already scaled (or in percent points) above.
                    "ci_low": ci_low * factor if ci_low is not None else None,
                    "ci_high": ci_high * factor if ci_high is not None else None,
                    "run_by": run_by,
                    "evaluator": evaluator,
                    "upstream_source": (host_of(src_link) or file_upstream) if external else None,
                    "snapshot": parsed.snapshot,
                    "reasoning_effort": effort,
                    "scaffold": scaffold,
                    "tools": _tools(_first(rec, TOOLS_COLS)),
                    "shots": _shots(_first(rec, SHOTS_COLS)),
                    "benchmark_version": _first(rec, VERSION_COLS),
                    "eval_date": (_first(rec, DATE_COLS) or "")[:10] or None,
                    "source_url": src_link or rec.get("Log viewer") or fallback_url,
                    "license": licence,
                    "redistribute": (not external) or is_permissive(src_link),
                    "attribution": attribution,
                    "raw_org": rec.get("Organization") or meta.get("organization"),
                    "raw_display_name": rec.get("Name") or meta.get("display_name"),
                    "raw_model_group": meta.get("model_group"),
                    "raw_release_date": rec.get("Release date") or meta.get("date"),
                    "extra": {
                        "file": fname,
                        "epoch_id": _upstream_id(rec),
                        "notes": (rec.get("Notes") or "")[:300],
                        "leaderboard_updated": rec.get("Last updated"),
                    },
                    "_row_key": row_key,
                }
            )
        if spec.unit == "percent" and any(not -1e-9 <= r["value"] <= 100 + 1e-9 for r in rows):
            raise ValueError(f"epoch: {fname}: percent values outside [0, 100] after scale {spec.scale}")
        if spec.unit == "percent" and (spec.scale or 1.0) < 1.0 and raw_values and max(raw_values) <= 1.0:
            raise ValueError(f"epoch: {fname}: values look like fractions in a 0-100 file (max {max(raw_values)})")
        for n, what in (
            (no_model, "scored row(s) without 'Model version' skipped"),
            (disagree, "row(s) where the version suffix and the label disagree on effort (suffix used)"),
            (implausible, f"standard error(s) below {MIN_STDERR_PP} pp dropped as implausible"),
        ):
            if n:
                log.warning("epoch: %s: %d %s", fname, n, what)
        return rows

    def _eci_rows(self, z: zipfile.ZipFile) -> list[dict]:
        """Epoch Capabilities Index rows (a composite index keyed by Epoch model *group* names)."""
        if ECI_FILE not in z.namelist():
            log.warning("epoch: %s missing from zip", ECI_FILE)
            return []
        rows = []
        for rec in _read(z, ECI_FILE).to_dict("records"):
            value = _num(rec.get("eci"))
            if value is None or not rec.get("Model"):
                continue
            rows.append(
                {
                    "raw_model": rec["Model"],
                    "raw_benchmark": ECI_BENCHMARK,
                    "value": value,
                    "unit": "score",
                    "ci_low": _num(rec.get("eci_ci_low")),
                    "ci_high": _num(rec.get("eci_ci_high")),
                    "evaluator": "Epoch AI",
                    "source_url": ECI_PAGE,
                    "raw_org": rec.get("Organization"),
                    "raw_display_name": rec.get("Display name"),
                    "raw_model_group": rec["Model"],
                    "raw_release_date": rec.get("date"),
                    "extra": {"file": ECI_FILE, "accessibility": rec.get("Model accessibility")},
                    "_row_key": rec["Model"],
                }
            )
        return rows

    # ------------------------------------------------------------------ contract
    def parse(self, raw_dir: Path) -> pd.DataFrame:
        by_id = self._registry(raw_dir)
        self.notes = {"skipped": {}, "unmapped": {}}
        with zipfile.ZipFile(raw_dir / ZIP_NAME) as z:
            specs, _ = self._specs(_read(z, "benchmark_metadata.csv"))
            models = self._models(z)
            as_of = self._as_of(z)
            rows: list[dict] = []
            n_mapped = 0
            for fname in sorted(z.namelist()):
                if not fname.endswith(".csv") or "/" in fname or fname.endswith("_metadata.csv"):
                    continue
                if fname in SKIP:
                    self.notes["skipped"][fname] = SKIP[fname]
                    log.info("epoch: skip %s (%s)", fname, SKIP[fname])
                    continue
                if fname not in specs:
                    self.notes["unmapped"][fname] = "no FileSpec (not in benchmark_metadata.csv or OVERRIDES)"
                    continue
                n_mapped += 1
                entry = _entry_for(by_id, specs[fname].benchmark, fname)
                if reason := _skip_reason(entry, specs[fname]):
                    self.notes["unmapped"][fname] = reason
                    continue
                rows.extend(self._file_rows(fname, _read(z, fname), specs[fname], models, entry))
            rows.extend(self._eci_rows(z))
        n_no_entry = sum(r == NO_ENTRY for r in self.notes["unmapped"].values())
        if n_no_entry > n_mapped / 2:  # One new file may lack an entry; most of them means the join itself broke.
            raise ValueError(f"epoch: registry join failed: {n_no_entry} of {n_mapped} files have {NO_ENTRY}")
        if self.notes["unmapped"]:  # Surfaced loudly and in the status file, never guessed.
            listing = ", ".join(f"{f} ({r})" for f, r in self.notes["unmapped"].items())
            log.warning("epoch: %d unmapped file(s) skipped: %s", len(self.notes["unmapped"]), listing)
        for r in rows:
            r["source_as_of"] = as_of
            r["attribution"] = r.get("attribution", self.attribution).replace("{as_of}", as_of)  # Not .format: URLs.
        df = finalize_rows(type(self), rows, fetched_at=now_iso())
        _log_hidden_settings(df)
        return df

    def registry(self, raw_dir: Path) -> pd.DataFrame:
        """Epoch model metadata (curated model groups, dates, organisations) as schema.MODEL_COLUMNS."""
        with zipfile.ZipFile(raw_dir / ZIP_NAME) as z:
            df = _read(z, "model_metadata.csv")
        df["model_version"] = df["model_version"].str.strip()  # Same keys as parse() looks up.
        df = df[df["model_version"] != ""].rename(columns={"model_version": "raw_model", "date": "release_date"})
        return df.assign(source_id=self.id)[MODEL_COLUMNS].reset_index(drop=True)

    def benchmarks(self, raw_dir: Path) -> pd.DataFrame:
        """One row per emitted benchmark: benchmark_metadata.csv joined to the benchmarks.json registry.

        Join key (verified on the 2026-12-08 download): the registry `id` equals the benchmark name for
        files Epoch ran itself ("GPQA diamond") and the file stem for `*_external.csv` mirrors
        ("aider_polyglot"). Files parse() would skip (no entry, unstated non-percent unit) are left out too.
        """
        by_id = self._registry(raw_dir)
        with zipfile.ZipFile(raw_dir / ZIP_NAME) as z:
            specs, by_name = self._specs(_read(z, "benchmark_metadata.csv"))
            present = set(z.namelist())
        emitted = {
            s.benchmark: (s, f)
            for f, s in specs.items()
            if f in present and f not in SKIP and not _skip_reason(_entry_for(by_id, s.benchmark, f), s)
        }
        rows = [self._benchmark_row(n, s, f, by_name.get(n, {}), by_id) for n, (s, f) in sorted(emitted.items())]
        eci = by_id.get("eci", {})
        rows.append(
            {
                "source_id": self.id,
                "raw_benchmark": ECI_BENCHMARK,
                "source_slug": eci.get("slug", "eci"),
                "title": eci.get("title") or ECI_BENCHMARK,
                "short_description": (eci.get("short_description") or "").strip() or None,
                "page_url": ECI_PAGE,
                "creator": eci.get("creator"),
                "unit": "score",
                "higher_is_better": True,
            }
        )
        return pd.DataFrame(rows, columns=BENCHMARK_COLUMNS).astype(object).where(lambda d: d.notna(), None)

    def _benchmark_row(self, name: str, spec: FileSpec, fname: str, meta: dict, by_id: dict) -> dict:
        """Registry row for one benchmark; chance/ceiling only for percent units (fractions after `scale`)."""
        entry = _entry_for(by_id, name, fname)
        pct = spec.unit == "percent"

        def to_pct(col: str) -> float | None:
            # benchmark_metadata stores random_baseline/score_ceiling as fractions *after* scale (Aider: scale
            # 0.01, ceiling 1.0, best 88%), so percent = fraction x 100. Rounded to drop float noise (97.00..01).
            v = _num(meta.get(col))
            return round(v * 100, 10) if pct and v is not None else None

        return {
            "source_id": self.id,
            "raw_benchmark": name,
            "source_slug": entry.get("slug"),
            "title": entry.get("title") or name,
            "short_description": (entry.get("short_description") or "").strip() or None,
            "page_url": _page_url(entry),
            # For "model-developer" entries Epoch's homepage_link is where the *scores* came from (ANLI -> the Phi-3
            # report, GSM8K -> HELM; 19 entries checked 2026-12-09), not the benchmark's home. Each score row keeps
            # that link as source_url, so it is dropped here; papers are curated in config/benchmarks.yaml.
            "homepage": entry.get("homepage_link") if entry.get("evaluator") != "model-developer" else None,
            "paper": entry.get("paper_link"),
            "creator": entry.get("creator"),
            "domains": "|".join(_domains(entry.get("domains"))) or None,
            "unit": spec.unit,
            "higher_is_better": not entry.get("lower_is_better", False),
            "chance": to_pct("random_baseline"),
            "ceiling": to_pct("score_ceiling"),
            "release_date": meta.get("release_date") or None,
            "superseded_by": meta.get("superseded_by") or None,
            "in_composite": str(meta.get("in_eci", "")).strip().lower() == "true" if meta else None,
        }
