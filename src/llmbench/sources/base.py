"""Source adapter contract, registry and shared row-finalisation helpers.

Global context:
    One adapter per upstream leaderboard (Epoch AI, LMArena, OpenRouter, ...). The fetch phase
    (fetch.py) treats every adapter identically: call `fetch()` (network only, saves verbatim
    payloads under data/raw/<source>/<date>/), then `parse()` (pure, returns score rows), then
    validate and gate. Static metadata (licence, attribution, cadence...) lives as class
    attributes so the /sources page, the licensing notes and the HF dataset card are generated
    from one place. Adding a source = one new module here + a fixture test.

Local explanation:
    * `@register` adds a subclass to `REGISTRY` by its `id`.
    * `finalize_rows()` turns adapter-produced dicts into a frame with exactly SCORE_COLUMNS,
      filling source-level defaults and computing `score_id`.
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar, Literal

import pandas as pd

from llmbench.http import Http
from llmbench.schema import BOOL_COLUMNS, SCORE_COLUMNS, score_id

log = logging.getLogger(__name__)
REGISTRY: dict[str, type[SourceAdapter]] = {}


def register(cls: type[SourceAdapter]) -> type[SourceAdapter]:
    """Class decorator: add an adapter to REGISTRY under its unique `id`."""
    if cls.id in REGISTRY:
        raise ValueError(f"duplicate source id {cls.id!r}")
    REGISTRY[cls.id] = cls
    return cls


class SourceAdapter(ABC):
    """Base class every source adapter implements."""

    id: ClassVar[str]  # Short stable identifier, also the filename data/sources/<id>.csv.
    name: ClassVar[str]  # Human-readable name shown on the site.
    homepage: ClassVar[str]  # Leaderboard page for humans.
    data_url: ClassVar[str]  # Machine-readable endpoint fetched.
    terms_url: ClassVar[str]  # Licence / terms page that permits reuse.
    license: ClassVar[str]  # SPDX-like licence string, e.g. "CC-BY-4.0".
    attribution: ClassVar[str]  # Citation line; may contain {as_of}.
    tier: ClassVar[Literal["A", "B", "C"]]
    cadence: ClassVar[Literal["daily", "weekly", "frozen"]]
    default_run_by: ClassVar[str]  # Who runs the evals by default (developer/maintainer/third_party/community).
    redistribute: ClassVar[bool]  # May rows be included in the HF dataset?
    requires_env: ClassVar[tuple[str, ...]] = ()  # Secrets needed; missing => source skipped, last-good kept.

    def __init__(self, secrets: dict[str, str] | None = None):
        self.secrets = secrets or {}
        # Filled by parse(): files or tables the adapter skipped and why ({"skipped": {...}, "unmapped": {...}}).
        # fetch.py copies it into data/status/sources.json so a silently ignored upstream file is visible.
        self.notes: dict[str, dict[str, str]] = {}

    @abstractmethod
    def fetch(self, raw_dir: Path, http: Http) -> None:
        """Download payload(s) verbatim into raw_dir. Network I/O only; no parsing."""

    @abstractmethod
    def parse(self, raw_dir: Path) -> pd.DataFrame:
        """Parse raw_dir into a frame with SCORE_COLUMNS (use finalize_rows). Pure: no network."""

    def registry(self, raw_dir: Path) -> pd.DataFrame | None:
        """Optional model registry rows (canonical metadata) offered by this source; None by default."""
        return None

    def benchmarks(self, raw_dir: Path) -> pd.DataFrame | None:
        """Optional benchmark registry rows (schema.BENCHMARK_COLUMNS) for the catalog; None by default."""
        return None

    def usage(self, raw_dir: Path) -> pd.DataFrame | None:
        """Optional model-usage rows (e.g. OpenRouter daily tokens): shown as usage, never quality. None by default."""
        return None

    @classmethod
    def metadata(cls) -> dict:
        """Static metadata as a plain dict (for status JSON, site and licensing docs)."""
        keys = ("id", "name", "homepage", "data_url", "terms_url", "license", "attribution", "tier", "cadence")
        meta = {k: getattr(cls, k) for k in keys}
        meta.update(default_run_by=cls.default_run_by, redistribute=cls.redistribute, requires_env=cls.requires_env)
        return meta


def now_iso() -> str:
    """Current UTC time as ISO-8601 with Z suffix (second precision)."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def finalize_rows(adapter: type[SourceAdapter], rows: list[dict], fetched_at: str) -> pd.DataFrame:
    """Fill source-level defaults, compute score_id, and return a frame with exactly SCORE_COLUMNS."""
    out = []
    for r in rows:
        row = {c: None for c in SCORE_COLUMNS}  # Every column present, missing -> None.
        row.update(
            source_id=adapter.id,
            run_by=adapter.default_run_by,
            license=adapter.license,
            redistribute=adapter.redistribute,
            attribution=adapter.attribution,
            source_url=adapter.homepage,
            fetched_at=fetched_at,
        )
        row_key = r.pop("_row_key", None)  # Source-specific unique key (e.g. Epoch Airtable id).
        extra = r.pop("extra", None)
        row.update({k: v for k, v in r.items() if v is not None and v != ""})  # Adapter values override defaults.
        if row["attribution"] and row["source_as_of"]:  # Licence citations name the data's date (CC BY 4.0 s.3).
            row["attribution"] = row["attribution"].replace("{as_of}", str(row["source_as_of"]))  # Not .format: URLs.
        if isinstance(extra, dict):
            extra = {k: v for k, v in extra.items() if v not in (None, "")}
            row["extra"] = json.dumps(extra, sort_keys=True, ensure_ascii=False) if extra else None
        row["score_id"] = score_id(row, row_key)
        out.append(row)
    df = pd.DataFrame(out, columns=SCORE_COLUMNS)
    for col in BOOL_COLUMNS:  # Python bool/None in an object column, identical to schema.read_scores output.
        df[col] = pd.Series([None if v is None else bool(v) for v in df[col]], index=df.index, dtype=object)
    exact = df.drop(columns="fetched_at").astype(str).duplicated()  # Equal in every column: a harmless copy.
    if exact.any():
        log.warning("%s: dropped %d exact duplicate record(s)", adapter.id, int(exact.sum()))
        df = df[~exact].reset_index(drop=True)
    clash = int(df["score_id"].duplicated().sum())
    if clash:  # Same id, different content: kept, so schema validation fails and the gate keeps last-good.
        log.error("%s: %d record(s) share a score_id with different content", adapter.id, clash)
    return df
