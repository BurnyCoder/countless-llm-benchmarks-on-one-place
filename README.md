# Countless LLM Benchmarks on One Place

**One website and one open dataset that aggregate the most used, most popular and most useful LLM benchmarks: a models × benchmarks score matrix in which every number links back to who measured it, how, and under which license.**

> Status: under construction. Milestones M0–M2 are built: the Epoch AI source, model-name resolution, one headline score per model and benchmark, and the static site. The daily refresh, GitHub Pages deployment and more sources come next. See [reports/plan.md](reports/plan.md) and [reports/progress.md](reports/progress.md); current counts are in [data/processed/summary.json](data/processed/summary.json).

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
uv sync                              # create .venv and install dependencies
uv run llmbench info                 # check settings and which API keys are present (values are never printed)
uv run pytest -m "not live"          # run the offline test suite
uv run llmbench fetch --only epoch   # download Epoch AI's benchmark data (no key needed) into data/sources/
uv run llmbench fetch --only epoch --offline          # re-parse the last download in data/raw/ (no network)
uv run llmbench fetch --only epoch --offline --force  # accept a reviewed change that the comparison gates reject
uv run llmbench build                # resolve names, pick headline scores, write data/processed/ and the site JSON
cd site && npm ci && npm run dev     # site at http://localhost:4321/countless-llm-benchmarks-on-one-place/
```

What `llmbench build` does, in order:

1. Load every source's last good CSV from `data/sources/`.
2. Map each raw model name to a canonical `org/model` id (`resolve.py`).
3. Pick one headline score per model and benchmark with a fixed rule that never looks at the value (`merge.py`; rule on the site's About page).
4. Check the global publish gate (`validate.py`).
5. Write `data/processed/` and the JSON that the Astro site in `site/` renders (`export_site.py`).

Each step logs to the terminal and to a timestamped file in `logs/`.

API keys go in a local `.env` file, which is gitignored. Copy [.env.example](.env.example) to start.

## License

Code: MIT. The catalog, popularity index and analysis that this project produces: CC BY 4.0. Data from each upstream source keeps its own license; see the site's `/sources` page (a generated `docs/licensing.md` is planned for M9). Code license: [LICENSE](LICENSE).
