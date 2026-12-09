"""Benchmark catalog: which raw (source, benchmark) names are the same benchmark, and its category.

Global context:
    Sources name benchmarks differently ("GPQA diamond" at Epoch, other spellings elsewhere). The
    catalog maps each exact (source_id, raw_benchmark) pair to one canonical benchmark id. Matching is
    exact on purpose: benchmark versions differ (SWE-bench Verified vs Full), and a fuzzy merge would
    silently average different tests (plan "Entity resolution", step 5).

Local explanation:
    * `config/benchmarks.yaml` holds curated entries: id -> {name, category, aliases, optional overrides}.
      It stays small; descriptions, links, chance and ceiling join from the source registries
      (data/registry/<source>_benchmarks.csv) at build time, so text is never hand-copied.
    * Any registry benchmark without a curated alias becomes an *auto* entry (curated=False): it still
      shows up after a daily refresh, with its category taken from the source's primary domain.
    * `seed_catalog` writes auto entries into the YAML for human review; it never edits curated ones.
    * Categories follow Epoch AI's 13 benchmark domains (https://epoch.ai/data/benchmarks.json `domains`,
      verified 2026-12-08), plus three for content Epoch's vocabulary does not cover. They are fixed
      before any analysis (reports/preregistration.md, Amendment 1).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from llmbench.fileio import _atomic_write_text
from llmbench.schema import BENCHMARK_COLUMNS, MODEL_COLUMNS, Unit

log = logging.getLogger(__name__)

CATEGORIES: dict[str, str] = {
    # Epoch AI benchmark domains, slugified (13).
    "agent": "Agent",
    "software-engineering": "Software engineering",
    "multimodal": "Multimodal",
    "games": "Games",
    "science": "Science",
    "long-context": "Long context",
    "mathematics": "Mathematics",
    "conceptual-reasoning": "Conceptual reasoning",
    "world-knowledge": "World knowledge",
    "language-understanding": "Language understanding",
    "computer-use": "Computer use",
    "writing-creativity": "Writing & creativity",
    "other": "Other",
    # Added for sources outside Epoch's vocabulary.
    "human-preference": "Human preference (general-purpose arenas)",
    "factuality": "Factuality & hallucination",
    "composite-index": "Composite index (excluded from analyses)",
}
_LABEL_TO_SLUG = {label: slug for slug, label in CATEGORIES.items()}
HEADER = (
    "# Curated benchmark catalog. Edit by hand; `llmbench catalog-seed` only appends new entries.\n"
    "# id -> name, category (see llmbench/catalog.py CATEGORIES), aliases {source_id: [exact raw names]},\n"
    "# optional overrides: description, homepage, paper, unit, higher_is_better, chance, ceiling,\n"
    "# superseded_by, frozen, notes. Everything else joins from data/registry/<source>_benchmarks.csv.\n"
)


class Benchmark(BaseModel):
    """One canonical benchmark. Optional fields override what the source registries say."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    category: str
    aliases: dict[str, list[str]]
    curated: bool = True  # False = derived automatically from a source registry (not in the YAML).
    description: str | None = None
    homepage: str | None = None
    paper: str | None = None
    unit: Unit | None = None
    higher_is_better: bool | None = None
    chance: float | None = None
    ceiling: float | None = None
    superseded_by: str | None = None
    frozen: bool = False  # Leaderboard no longer updated (shown as historical).
    notes: str | None = None

    @field_validator("category")
    @classmethod
    def _known_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"unknown category {v!r}; choose from {sorted(CATEGORIES)}")
        return v


def _text(v: object) -> str | None:
    """Non-empty string or None (frames may carry NaN or None for missing cells)."""
    return v if isinstance(v, str) and v else None


def slugify(text: str) -> str:
    """Lowercase ASCII slug: runs of anything but [a-z0-9] become one dash."""
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _check_unique(entries: list[Benchmark]) -> None:
    """Raise if two entries share an id or claim the same (source, raw_benchmark) alias."""
    seen: dict[tuple[str, str], str] = {}
    ids = [e.id for e in entries]
    if dupes := sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"duplicate benchmark id(s): {dupes}")
    for e in entries:
        for src, names in e.aliases.items():
            for raw in names:
                if (src, raw) in seen:
                    raise ValueError(f"alias {src}:{raw!r} claimed by both {seen[(src, raw)]} and {e.id}")
                seen[(src, raw)] = e.id


def load_curated(path: Path) -> list[Benchmark]:
    """Load and validate the curated YAML (id -> fields). Missing file -> empty catalog."""
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    try:
        entries = [Benchmark(id=k, **v) for k, v in data.items()]
    except ValidationError as exc:
        raise ValueError(f"{path}: {exc}") from exc
    _check_unique(entries)
    return entries


def _free_id(base: str, source: str, ids: set[str]) -> str:
    """`base`, else `base-<source>`, else `base-<source>-2`, ...: never an id already taken (no silent merge)."""
    if base not in ids:
        return base
    candidate, n = f"{base}-{source}", 2
    while candidate in ids:
        candidate, n = f"{base}-{source}-{n}", n + 1
    return candidate


def auto_entries(registry: pd.DataFrame, taken: set[tuple[str, str]], ids: set[str]) -> list[Benchmark]:
    """Entries for registry benchmarks not yet aliased: id = source slug, category = primary source domain."""
    out: list[Benchmark] = []
    ids = set(ids)
    for r in registry.to_dict("records"):
        key = (r["source_id"], r["raw_benchmark"])
        if key in taken:
            continue
        bid = _free_id(slugify(_text(r.get("source_slug")) or r["raw_benchmark"]), slugify(r["source_id"]), ids)
        primary = (_text(r.get("domains")) or "").split("|")[0]
        out.append(
            Benchmark(
                id=bid,
                name=_text(r.get("title")) or r["raw_benchmark"],
                category=_LABEL_TO_SLUG.get(primary, "other"),  # Unknown/missing domain -> "other", not a guess.
                aliases={r["source_id"]: [r["raw_benchmark"]]},
                curated=False,
            )
        )
        ids.add(bid)
        taken.add(key)
    return out


def build_catalog(curated: list[Benchmark], registry: pd.DataFrame) -> list[Benchmark]:
    """Curated entries plus auto entries for every unaliased registry benchmark."""
    taken = {(s, n) for e in curated for s, names in e.aliases.items() for n in names}
    catalog = curated + auto_entries(registry, taken, {e.id for e in curated})
    _check_unique(catalog)
    return catalog


def alias_index(catalog: list[Benchmark]) -> dict[tuple[str, str], str]:
    """(source_id, raw_benchmark) -> benchmark id. Exact strings only."""
    return {(s, n): e.id for e in catalog for s, names in e.aliases.items() for n in names}


def load_registries(registry_dir: Path, kind: str = "benchmarks") -> pd.DataFrame:
    """All data/registry/<source>_<kind>.csv files concatenated (kind: benchmarks | models)."""
    frames = [
        pd.read_csv(p, dtype=str, keep_default_na=False).replace("", None)
        for p in sorted(registry_dir.glob(f"*_{kind}.csv"))
    ]
    cols = BENCHMARK_COLUMNS if kind == "benchmarks" else MODEL_COLUMNS
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=cols)


def source_aliases(path: Path, source_id: str) -> set[str]:
    """Raw benchmark names the curated catalog maps for one source (empty if the file is missing).

    The fetch gate refuses a refresh in which any of them disappears (M1 review, finding 1).
    """
    if not path.is_file():
        return set()
    return {n for e in load_curated(path) for n in e.aliases.get(source_id, [])}


def seed_catalog(path: Path, registry: pd.DataFrame) -> list[str]:
    """Append auto entries to the curated YAML as text (curated entries and comments untouched). Returns ids added."""
    curated = load_curated(path)
    taken = {(s, n) for e in curated for s, names in e.aliases.items() for n in names}
    new = auto_entries(registry, taken, {e.id for e in curated})
    if not new:
        return []
    block = {e.id: e.model_dump(include={"name", "category", "aliases"}) for e in new}
    text = path.read_text(encoding="utf-8").rstrip("\n") + "\n" if path.is_file() else HEADER
    # Appending text instead of re-dumping the whole file keeps the hand-written provenance comments
    # (PyYAML's safe_dump cannot round-trip comments).
    _atomic_write_text(path, text + yaml.safe_dump(block, sort_keys=False, allow_unicode=True, width=110))
    log.info("catalog-seed: added %d entr%s to %s", len(new), "y" if len(new) == 1 else "ies", path)
    return [e.id for e in new]
