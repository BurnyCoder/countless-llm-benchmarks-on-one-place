# Countless LLM Benchmarks on One Place

**One website and one open dataset that aggregate the most used, most popular and most useful LLM benchmarks: a models × benchmarks score matrix in which every number links back to who measured it, how, and under which license.**

> Status: under construction. Milestones M0–M4 are built: three sources (Epoch AI, LMArena, OpenRouter), model-name resolution, one headline score per model and benchmark, the static site, and its daily refresh and deployment. More sources come next (M5). See [reports/plan.md](reports/plan.md) and [reports/progress.md](reports/progress.md); current counts are in [data/processed/summary.json](data/processed/summary.json).

**Live site: [burnycoder.github.io/countless-llm-benchmarks-on-one-place](https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/)**

<a href="https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/matrix/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/matrix-dark.png"><img src="docs/images/matrix-light.png" alt="Score matrix: rows are models, columns are benchmarks, and each cell's colour is the score's percentile within its benchmark; filters for category, headline source, minimum coverage, weights and release date sit above the grid."></picture></a>

| [A benchmark page](https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/benchmarks/gpqa-diamond/) (GPQA Diamond) | [A model page](https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/models/anthropic/claude-opus-5-5/) (Claude Opus 5.5) |
|---|---|
| <a href="https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/benchmarks/gpqa-diamond/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/benchmark-dark.png"><img src="docs/images/benchmark-light.png" alt="GPQA Diamond page: metadata (category, metric, chance level, ceiling, best score) and the frontier over time, a step line of the best score so far over every model's score by release date, with chance and ceiling lines."></picture></a> | <a href="https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/models/anthropic/claude-opus-5-5/"><picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/model-dark.png"><img src="docs/images/model-light.png" alt="Claude Opus 5.5 page: metadata, the names the model has in each source, and one dot per benchmark showing its percentile, grouped by category."></picture></a> |

Screenshots of the site built from the data of 2026-12-09, in light and dark mode (GitHub shows the one matching your theme). Every number in them comes from `data/processed/`.

<details><summary>Regenerate the screenshots</summary>

Build the site and start the preview (`npm --prefix site run build`, then `npm --prefix site run preview -- --port 4321`), then capture each page with headless Edge or Chrome. Use `preferredColorScheme=1` for light and `0` for dark:

```bash
msedge --headless=new --hide-scrollbars --blink-settings=preferredColorScheme=1 --window-size=1440,1250 --virtual-time-budget=15000 --screenshot=docs/images/matrix-light.png http://localhost:4321/countless-llm-benchmarks-on-one-place/matrix/
```

Window sizes used: matrix 1440×1250, benchmark page 1440×960, model page 1440×900.

</details>

## Why

Scores for frontier models are scattered over dozens of leaderboards. Existing aggregators each
fall short in at least one way: they mix developer self-reported numbers with independent runs
without labelling them, they do not publish how they combine scores, their data is not open, or
they cover only a few benchmarks. See [reports/state-of-the-art-review.md](reports/state-of-the-art-review.md).

## What it will do

1. **Fetch** public leaderboards every day: Epoch AI Benchmarking Hub, LMArena, the OpenRouter Data API, and roughly 15 more.
2. **Resolve** every model and benchmark name to a canonical ID. No fuzzy auto-merging: a human reviews each alias, and two dated releases of one name ("Qwen-Max (0919)" vs Qwen2.5-Max of 2025-01-25) never share an ID.
3. **Merge** everything into one matrix, keeping provenance for each score: who ran it, when, and with which settings and license.
4. **Rank benchmarks by popularity**, using lab adoption, third-party coverage, citations, downloads and GitHub stars.
5. **Analyse** how the benchmarks relate. The analysis was preregistered in [reports/preregistration.md](reports/preregistration.md).
6. **Publish** a static website on GitHub Pages and a dataset on Hugging Face.

## Sources ingested now

| Source | What it contributes | Access | License and attribution |
|---|---|---|---|
| [Epoch AI Benchmarking Hub](https://epoch.ai/benchmarks) | Epoch's own runs plus scores it compiles from papers, labs and leaderboards (84 benchmarks) | public zip | CC BY 4.0; compiled rows keep their upstream terms and name their origin |
| [LMArena](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset) | Human-preference ratings (Elo-style, with confidence intervals) of the text, vision, WebDev, search, document and agent arenas, `overall` category | Hugging Face dataset only; the arena website's terms forbid scraping | CC BY 4.0 |
| [OpenRouter Data API](https://openrouter.ai/docs/cookbook/administration/data-api) | Artificial Analysis indices, Design Arena ratings and OpenRouter's own evals; daily token usage (shown as usage, never as quality); the model listing used for name matching | `/benchmarks` and `/datasets/rankings-daily` need `OPENROUTER_API_KEY`; `/models` is public | CC BY 4.0; every page cites "Source: … via OpenRouter (openrouter.ai/rankings), as of <date>" for each upstream it shows, Artificial Analysis included |

Artificial Analysis data reaches the site only through OpenRouter's CC BY endpoint: the free tier of [AA's own API](https://artificialanalysis.ai/data-api) is for internal use only. How each model name was matched, and the aliases a human approved, are in [reports/reviews/2026-12-09-m4-alias-review.md](reports/reviews/2026-12-09-m4-alias-review.md). The independent review of M4, and what was fixed, is in [reports/reviews/2026-12-09-m4-review.md](reports/reviews/2026-12-09-m4-review.md).

## Quick start

```bash
uv sync                              # create .venv and install dependencies
uv run llmbench info                 # check settings and which API keys are present (values are never printed)
uv run pytest -m "not live"          # run the offline test suite
uv run llmbench fetch --only epoch   # download Epoch AI's benchmark data (no key needed) into data/sources/
uv run llmbench fetch --only lmarena # LMArena's Hugging Face dataset (no key needed)
uv run llmbench fetch --only openrouter               # needs OPENROUTER_API_KEY in .env; skipped without it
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

## Daily refresh and deployment

The site is published at **https://burnycoder.github.io/countless-llm-benchmarks-on-one-place/** by three GitHub Actions workflows:

| Workflow | When | What it does |
|---|---|---|
| [`ci.yml`](.github/workflows/ci.yml) | every pull request | secret scan, lint, offline tests, offline data and site build |
| [`refresh.yml`](.github/workflows/refresh.yml) | daily at 04:23 UTC, or by hand | `llmbench refresh` (fetch, then build), offline tests, a job summary from `llmbench status`, then a commit of changed data to `main` and a deploy |
| [`deploy.yml`](.github/workflows/deploy.yml) | merge to `main`, by hand, or called by `refresh.yml` | `llmbench build`, Astro build, publish to GitHub Pages |

A failing source keeps its last good data and is marked on the site's Sources page. If the global gate fails (too many headline scores lost, or no main source refreshed within 7 days), nothing is committed or deployed. Run by hand from the Actions tab or with:

```bash
gh workflow run refresh.yml                           # normal refresh
gh workflow run refresh.yml -f only=epoch             # one source
gh workflow run refresh.yml -f force_fail=epoch       # prove that a failing source keeps its last good data
gh workflow run refresh.yml -f accept_drop=true       # accept a reviewed change that the gates reject
```

Keyed sources read their key from the repository's Actions secrets (`OPENROUTER_API_KEY`, `HF_TOKEN`); without it the source is skipped and keeps its last good data.

## License

Code: MIT. The catalog, popularity index and analysis that this project produces: CC BY 4.0. Data from each upstream source keeps its own license; see the site's `/sources` page (a generated `docs/licensing.md` is planned for M9). Code license: [LICENSE](LICENSE).
