"""Configuration loading: secrets from the environment / .env and methodology from config/settings.yaml.

Global context:
    Every phase of the pipeline (fetch, resolve, merge, popularity, analysis, export) reads its
    thresholds and paths from one frozen `Settings` object so that a run is fully described by
    (code version, config/*.yaml, input data). Secrets never live in YAML; they come from the
    process environment (GitHub Actions secrets) or the local, gitignored `.env` file.

Local explanation:
    * `find_root()` locates the repository root (directory holding pyproject.toml).
    * `load_secrets()` reads ONLY the keys this project needs, giving process environment
      precedence over `.env` (standard 12-factor behaviour), and warns about duplicated keys
      because python-dotenv silently keeps the LAST occurrence.
      Source: python-dotenv docs, https://github.com/theskumar/python-dotenv#readme
    * `Settings` is a pydantic v2 model validated from YAML.
      Source: pydantic docs, https://docs.pydantic.dev/latest/concepts/models/
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field

log = logging.getLogger(__name__)

# Keys the pipeline is allowed to read. Anything else in .env (the user's file holds many
# unrelated credentials) is deliberately ignored so it can never leak into logs or outputs.
SECRET_KEYS = ("OPENROUTER_API_KEY", "HF_TOKEN", "S2_API_KEY", "GITHUB_TOKEN")
# Non-secret runtime switches that may also be set via environment.
SWITCH_KEYS = ("HF_DATASET_REPO", "LLMBENCH_DISABLE", "LLMBENCH_FORCE_FAIL")


def find_root(start: Path | None = None) -> Path:
    """Return the repository root: env LLMBENCH_ROOT, else the first parent containing pyproject.toml."""
    if env_root := os.environ.get("LLMBENCH_ROOT"):  # Explicit override, used by tests.
        return Path(env_root).resolve()
    here = (start or Path(__file__)).resolve()  # Start from this file so CWD does not matter.
    for parent in [here, *here.parents]:  # Walk upwards until the project marker is found.
        if (parent / "pyproject.toml").is_file():
            return parent
    raise FileNotFoundError("Could not locate project root (no pyproject.toml above settings.py)")


def _duplicated_keys(env_file: Path, keys: tuple[str, ...]) -> list[str]:
    """List wanted keys that are defined more than once in env_file (python-dotenv keeps the last one)."""
    counts: dict[str, int] = {}
    for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        name = line.split("=", 1)[0].strip().removeprefix("export ").strip()  # "export X=1" is valid dotenv.
        if "=" in line and name in keys:
            counts[name] = counts.get(name, 0) + 1
    return [k for k, n in counts.items() if n > 1]


def load_secrets(root: Path | None = None) -> dict[str, str]:
    """Return {key: value} for SECRET_KEYS and SWITCH_KEYS; os.environ wins over .env. Never logs values."""
    root = root or find_root()
    env_file = root / ".env"
    file_vals: dict[str, str | None] = {}
    if env_file.is_file():
        file_vals = dotenv_values(env_file)  # Parses without mutating os.environ.
        for key in _duplicated_keys(env_file, SECRET_KEYS + SWITCH_KEYS):
            log.warning("%s is defined more than once in .env; python-dotenv uses the LAST one.", key)
    out: dict[str, str] = {}
    for key in SECRET_KEYS + SWITCH_KEYS:
        value = os.environ.get(key) or file_vals.get(key)  # Process env (CI secrets) has precedence.
        if value:
            out[key] = value.strip()
    return out


def mask(value: str | None) -> str:
    """Render a secret as 'set (len N)' or 'missing' so logs prove presence without revealing content."""
    return f"set (len {len(value)})" if value else "missing"


class GateSettings(BaseModel):
    """Data-quality gates applied per source and globally (see fetch.py / validate.py)."""

    model_config = ConfigDict(frozen=True)
    min_row_ratio: float = 0.70  # Reject a source refresh that loses >30% of rows vs last-good.
    max_benchmarks_lost: int = 1  # Reject if more than one benchmark disappears from a source.
    min_benchmark_rows: int = 20  # Per-benchmark row-ratio gate applies to benchmarks with at least this many rows.
    max_value_shift: float = 2.0  # Reject if a benchmark's median new/old value ratio leaves [1/x, x] (unit change).
    max_run_by_change: float = 0.05  # Reject if more than 5% of matched rows change run_by (provenance join broke).
    min_cell_ratio: float = 0.70  # Global gate on merged headline cells vs previous build.
    stale_days: int = 7  # A source not refreshed for this long is flagged "stale" on the site.


class Settings(BaseModel):
    """Methodology settings loaded from config/settings.yaml (all numbers documented there)."""

    model_config = ConfigDict(frozen=True)
    seed: int = 20261208  # Global RNG seed for bootstraps and permutations (reproducibility).
    bootstrap_b: int = 1000  # Number of bootstrap resamples for confidence intervals.
    http_timeout_s: float = 60.0  # Per-request timeout for source downloads.
    user_agent: str = "llmbench-aggregator (+https://github.com/BurnyCoder/countless-llm-benchmarks-on-one-place)"
    gates: GateSettings = Field(default_factory=GateSettings)
    popularity_weights: dict[str, float] = Field(default_factory=dict)  # Filled from YAML (M6).
    conflict_pp: float = 5.0  # Independent reports differing by more than this (points) are flagged.
    saturation_margin_pp: float = 5.0  # Frontier within this many points of the ceiling => saturated.
    min_pair_n: int = 15  # Minimum overlapping models for a correlation to be reported.


@lru_cache(maxsize=1)
def get_settings(root: str | None = None) -> Settings:
    """Load and cache Settings from <root>/config/settings.yaml (defaults if the file is absent)."""
    root_path = Path(root) if root else find_root()
    cfg = root_path / "config" / "settings.yaml"
    data = yaml.safe_load(cfg.read_text(encoding="utf-8")) if cfg.is_file() else {}  # safe_load: no code exec.
    return Settings.model_validate(data or {})


def paths(root: Path | None = None) -> dict[str, Path]:
    """Canonical project paths, created lazily by the phases that write to them."""
    root = root or find_root()
    return {
        "root": root,
        "config": root / "config",
        "raw": root / "data" / "raw",  # Gitignored verbatim downloads (CI artifact).
        "sources": root / "data" / "sources",  # Committed last-good parsed rows per source.
        "status": root / "data" / "status",  # Committed per-source status JSON.
        "registry": root / "data" / "registry",  # Committed append-only model registries.
        "popularity": root / "data" / "popularity",  # Committed weekly popularity signals.
        "processed": root / "data" / "processed",  # Committed merged outputs.
        "review": root / "data" / "review",  # Gitignored alias suggestions for human review.
        "logs": root / "logs",  # Gitignored timestamped logs.
        "reports": root / "reports",
        "figures": root / "reports" / "figures",
        "site_gen": root / "site" / "src" / "data" / "gen",  # Build-time JSON for Astro pages.
        "site_public": root / "site" / "public" / "data",  # Runtime JSON fetched by the browser.
    }
