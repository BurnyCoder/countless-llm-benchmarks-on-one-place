"""llmbench: aggregate many public LLM benchmark leaderboards into one provenance-tracked dataset.

Global context:
    This package is the data pipeline behind the "Countless LLM Benchmarks on One Place" website.
    It fetches leaderboards (Epoch AI, LMArena, OpenRouter, ...), resolves model and benchmark
    names to canonical IDs, merges them into a models x benchmarks matrix with per-score
    provenance, computes a benchmark popularity index and a light statistical analysis, and
    exports JSON for the static Astro site plus a Hugging Face dataset.

Local explanation:
    The command-line entry point lives in `llmbench.pipeline.main` (see pyproject `[project.scripts]`).
    Importing this package has no side effects.
"""

__version__ = "0.1.0"  # Single source of the package version; mirrored in pyproject.toml.
