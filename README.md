# Countless LLM Benchmarks on One Place

**One website and one open dataset that aggregate the most used, most popular and most useful LLM benchmarks: a models × benchmarks score matrix in which every number links back to who measured it, how, and under which license.**

> Status: under construction (milestone M0 — scaffold). See [reports/plan.md](reports/plan.md) and [reports/progress.md](reports/progress.md).

## Why

Scores for frontier models are scattered over dozens of leaderboards. Existing aggregators each
fall short in at least one way: they mix developer self-reported numbers with independent runs
without labelling them, they do not publish how they combine scores, their data is not open, or
they cover only a few benchmarks. See [reports/state-of-the-art-review.md](reports/state-of-the-art-review.md).

## What it will do

1. **Fetch** public leaderboards every day: Epoch AI Benchmarking Hub, LMArena, the OpenRouter Data API, and roughly 15 more.
2. **Resolve** every model and benchmark name to a canonical ID. No fuzzy auto-merging: a human reviews each alias.
3. **Merge** everything into one matrix, keeping provenance for each score: who ran it, when, and with which settings and license.
4. **Rank benchmarks by popularity**, using lab adoption, third-party coverage, citations, downloads and GitHub stars.
5. **Analyse** how the benchmarks relate. The analysis was preregistered in [reports/preregistration.md](reports/preregistration.md).
6. **Publish** a static website on GitHub Pages and a dataset on Hugging Face.

## Quick start

```bash
uv sync                      # create .venv and install dependencies
uv run llmbench info         # check settings and which API keys are present (values are never printed)
uv run pytest -m "not live"  # run the offline test suite
```

API keys go in a local `.env` file, which is gitignored. Copy [.env.example](.env.example) to start.

## License

Code: MIT. The catalog, popularity index and analysis that this project produces: CC BY 4.0. Data from each upstream source keeps its own license; see the `/sources` page and `docs/licensing.md`.
