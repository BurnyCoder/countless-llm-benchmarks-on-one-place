"""Canonical data schema for score rows, plus validation helpers.

Global context:
    Every source adapter emits rows with exactly these columns (raw names, before entity
    resolution). The merge phase later adds `model_id` / `benchmark_id`. Keeping one schema for
    all sources is what makes provenance comparable: every number carries who ran it, under
    which settings, from which URL and under which license. The field list follows the
    provenance recommendations collected in reports/literature-review.md §5 and §10 and is close
    in spirit to the Hugging Face `.eval_results` schema (https://huggingface.co/docs/hub/eval-results).

Local explanation:
    * `ScoreRow` (pydantic v2) validates one row; `validate_scores(df)` validates a whole frame
      and returns human-readable error strings instead of raising, so the fetch phase can keep
      last-good data when a source breaks. Docs: https://docs.pydantic.dev/latest/concepts/type_adapter/
    * `score_id(...)` is a stable 12-hex-char SHA-1 of the identifying fields.
"""

from __future__ import annotations

import hashlib
import math
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, field_validator, model_validator

RunBy = Literal["developer", "maintainer", "third_party", "community", "unknown"]
Unit = Literal["percent", "elo", "minutes", "score"]
INDEPENDENT_RUN_BY = ("maintainer", "third_party")  # Default inclusion set for analyses (preregistration §2).

# Column order of data/sources/<id>.csv (raw rows) - also the order adapters must produce.
SCORE_COLUMNS = [
    "score_id",
    "source_id",
    "raw_model",
    "raw_benchmark",
    "value",
    "unit",
    "stderr",
    "ci_low",
    "ci_high",
    "n_samples",
    "run_by",
    "evaluator",
    "verified",
    "upstream_source",
    "snapshot",
    "reasoning_effort",
    "scaffold",
    "tools",
    "shots",
    "pass_k",
    "benchmark_version",
    "eval_date",
    "source_as_of",
    "fetched_at",
    "source_url",
    "license",
    "redistribute",
    "attribution",
    "raw_org",
    "raw_display_name",
    "raw_model_group",
    "raw_release_date",
    "extra",
]
# Per-source benchmark registry (data/registry/<source>_benchmarks.csv): one row per raw_benchmark a source
# emits, carrying the source's own metadata so the catalog can join descriptions/links without hand-copying.
# chance/ceiling are in the canonical unit (percent points for percent benchmarks, else empty). From Epoch, ceiling
# is the ECI's fixed "highest achievable score", above which scores are capped
# (https://epoch.ai/publications/eci-bayesian-methodology), not the benchmark's own maximum.
BENCHMARK_COLUMNS = [
    "source_id",
    "raw_benchmark",
    "source_slug",
    "title",
    "short_description",
    "page_url",
    "homepage",
    "paper",
    "creator",
    "domains",  # Pipe-separated, source's own vocabulary, primary first.
    "unit",
    "higher_is_better",
    "chance",
    "ceiling",
    "release_date",
    "superseded_by",
    "in_composite",  # E.g. Epoch's in_eci flag.
]
# Per-source model registry (data/registry/<source>_models.csv), normalised so resolution is source-agnostic.
MODEL_COLUMNS = [
    "source_id",
    "raw_model",  # Exactly as it appears in that source's score rows.
    "model_group",  # Source's own grouping of configurations into one model (Epoch: model_group).
    "display_name",
    "organization",  # Raw organisation string(s); first listed is the developer.
    "release_date",
    "accessibility",  # E.g. "Open weights (unrestricted)", "API access".
]
# Columns that together identify a measurement (row_key disambiguates repeated rows within a source).
ID_FIELDS = (
    "source_id",
    "raw_model",
    "raw_benchmark",
    "snapshot",
    "reasoning_effort",
    "scaffold",
    "tools",
    "shots",  # Few-shot examples in the prompt ("0", "5", "few"): 0-shot and 5-shot are different measurements.
    "pass_k",
    "benchmark_version",
)
UNIT_RANGES: dict[str, tuple[float, float]] = {  # Plausible value ranges per unit (gate: values outside => reject).
    "percent": (0.0, 100.0),
    "elo": (0.0, 5000.0),
    "minutes": (0.0, 1e7),
    "score": (-1e12, 1e12),
}


# ID fields added after the first release are hashed only when set, so existing ids survive a schema extension.
LATER_ID_FIELDS = ("shots",)


def score_id(row: dict, row_key: str | None = None) -> str:
    """Stable short hash of the identifying fields (+ optional source-specific row key)."""
    parts = [str(row.get(f) or "") for f in ID_FIELDS if f not in LATER_ID_FIELDS] + [row_key or ""]
    parts += [f"{f}={row[f]}" for f in LATER_ID_FIELDS if row.get(f)]  # Named, so later fields cannot collide.
    return hashlib.sha1("\x1f".join(parts).encode("utf-8")).hexdigest()[:12]  # \x1f = unit separator.


class ScoreRow(BaseModel):
    """One reported measurement with full provenance (raw names; resolution happens later)."""

    model_config = ConfigDict(extra="forbid")
    score_id: str
    source_id: str
    raw_model: str
    raw_benchmark: str
    value: float
    unit: Unit
    stderr: float | None = None
    ci_low: float | None = None
    ci_high: float | None = None
    n_samples: float | None = None
    run_by: RunBy
    evaluator: str | None = None
    verified: bool | None = None
    upstream_source: str | None = None
    snapshot: str | None = None
    reasoning_effort: str | None = None
    scaffold: str | None = None
    tools: str | None = None
    shots: str | None = None
    pass_k: float | None = None
    benchmark_version: str | None = None
    eval_date: str | None = None
    source_as_of: str | None = None
    fetched_at: str
    source_url: str
    license: str
    redistribute: bool
    attribution: str
    raw_org: str | None = None
    raw_display_name: str | None = None
    raw_model_group: str | None = None
    raw_release_date: str | None = None
    extra: str | None = None

    @field_validator("value")
    @classmethod
    def _finite(cls, v: float) -> float:
        """Reject NaN/inf: a missing score must be absent, never a placeholder."""
        if not math.isfinite(v):
            raise ValueError("value must be finite")
        return v

    @model_validator(mode="after")
    def _in_unit_range(self) -> ScoreRow:
        """Catch values beyond the unit's range (e.g. a 0-100 score scaled as a fraction gives up to 10,000%).

        Values that come out too *small* (0-1 fractions read as 0-100) pass this check; they are caught by the
        adapter's scale check and by the value-shift gate in validate.py.
        """
        lo, hi = UNIT_RANGES[self.unit]
        if not lo - 1e-9 <= self.value <= hi + 1e-9:
            raise ValueError(f"value {self.value} outside plausible range [{lo}, {hi}] for unit {self.unit}")
        return self


_ROWS = TypeAdapter(list[ScoreRow])
NUMERIC_COLUMNS = ("value", "stderr", "ci_low", "ci_high", "n_samples", "pass_k")
BOOL_COLUMNS = ("verified", "redistribute")


def _to_bool(v: object) -> bool | None:
    """CSV text -> bool/None ('True'/'False'/'' as written by pandas)."""
    if v is None or (isinstance(v, float) and math.isnan(v)) or v == "":
        return None
    return str(v).strip().lower() in ("true", "1")


CORE_COLUMNS = ("score_id", "source_id", "raw_model", "raw_benchmark", "value", "unit")


def read_scores(path) -> pd.DataFrame:
    """Read a data/sources/*.csv score file with explicit dtypes (IDs stay strings, never parsed as numbers).

    Schema columns missing from the file (added to SCORE_COLUMNS after it was written, e.g. `shots`) come back
    empty, so a schema change never makes the previous last-good file unreadable; a file lacking CORE_COLUMNS
    is not a score file and raises ValueError.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])  # Everything as text first.
    if missing := [c for c in CORE_COLUMNS if c not in df.columns]:
        raise ValueError(f"{path}: not a score file (missing {missing})")
    for col in SCORE_COLUMNS:
        if col not in df.columns:
            df[col] = None
    for col in NUMERIC_COLUMNS:
        df[col] = pd.to_numeric(df[col]).astype(float)
    for col in BOOL_COLUMNS:
        df[col] = df[col].map(_to_bool).astype(object)
    text_cols = [c for c in SCORE_COLUMNS if c not in NUMERIC_COLUMNS and c not in BOOL_COLUMNS]
    df[text_cols] = df[text_cols].astype(object).where(df[text_cols].notna(), None)  # None, not NaN, for strings.
    return df[SCORE_COLUMNS + [c for c in df.columns if c not in SCORE_COLUMNS]]  # Extra columns kept: gate sees them.


def frame_to_records(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> list of dicts with NaN converted to None (pydantic and JSON want None)."""
    return df.astype(object).where(df.notna(), None).to_dict("records")


def validate_scores(df: pd.DataFrame, max_errors: int = 10) -> list[str]:
    """Validate a score frame; return up to max_errors readable error strings (empty list = valid)."""
    missing = [c for c in SCORE_COLUMNS if c not in df.columns]
    if missing:
        return [f"missing columns: {missing}"]
    extra_cols = [c for c in df.columns if c not in SCORE_COLUMNS]
    if extra_cols:
        return [f"unexpected columns: {extra_cols}"]
    errors: list[str] = []
    try:
        _ROWS.validate_python(frame_to_records(df[SCORE_COLUMNS]))
    except ValidationError as exc:
        for err in exc.errors()[:max_errors]:
            errors.append(f"row {err['loc'][0]} field {err['loc'][1:]}: {err['msg']}")
    dupes = df["score_id"].duplicated().sum()
    if dupes:
        errors.append(f"{dupes} duplicate score_id values")
    return errors
