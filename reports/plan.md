# Plan (approved 2026-12-08): "Countless LLM Benchmarks on One Place": an auto-refreshed LLM benchmark aggregator

## Status (updated 2026-12-09)
- M0–M3 are merged (PRs #1–#5) and M4 is complete on `feat/m4-lmarena-openrouter`; details and verification in `reports/progress.md`. M5–M9 are not started.
- Deviations from the plan, so far:
  - Missing matrix cells are blank, not hatched (texture is reserved for accessibility).
  - Merges keep their commits (merge commits, not squash), so stacked branches stay consistent.
  - The matrix hover tooltip shows score, percentile, independence, effort and source. Standard error, date, scaffold and licence are in the click-through provenance dialog, which keeps `matrix.json` small.
  - The matrix source filter selects the source of each cell's *headline* score; other sources' reports for that cell stay in its provenance dialog.
  - Design Arena's media categories (image, image editing, logo, graphic design, audio realism, text-to-speech) are not in the catalog: they score image or audio generation, not LLMs. Their rows are dropped at merge with a log line.
  - LMArena: `overall` category only. Per-category scores (coding, hard prompts, languages) are deferred, as planned. The style-controlled text and vision subsets are used: the [dataset card](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset) says style control became the default for those arenas on 2025-05-16.
  - Epoch's `webdev_arena_external` file (titled "Text Arena (Coding)" in Epoch's registry) is mapped to WebDev Arena (Code Arena) together with LMArena's `webdev` subset: its top rating matched the webdev subset (1,820 vs 1,817), not text-arena coding (1,567), when checked on 2026-12-09 (notes in `config/benchmarks.yaml`).
  - OpenRouter usage is shown per model page (a daily line). It is not in the matrix, and it plays no part in headline scores or analyses.
  - `llmbench aliases-suggest` is still not built. At M4's volume (2 unresolved names, 9 top-100 names on their own ids), a manual registry search per name was enough; see `reports/reviews/2026-12-09-m4-alias-review.md`.
  - Entity resolution compares snapshot dates (M4 review). A base-key match must fit a model's known versions; names one source lists side by side with differing dates are split; unplaceable undated siblings go to `unresolved.csv` as "dated-sibling". See `src/llmbench/resolve.py` steps 4–6.
  - OpenRouter usage keeps one series per API variant (paid vs `:free`), never a daily sum (M4 review #4).
  - Conflict flags stay percent-unit only. Elo reports from different leaderboard snapshots are not compared at a fixed threshold; a rank-based agreement check is deferred to M7 (M4 review #6).
  - Model fields `family`, `params` and the OpenRouter slug are still not stored: OpenRouter `/models` gives neither family nor parameter count, and the slug is kept among each model's known names.
  - Headline rule: thinking budget, plain model, the benchmark's usual shot setting and the source snapshot break ties between effort and date (preregistration Amendment 2).
  - Stricter per-source gates than planned (see Gates), a format break fails the whole source, and `llmbench fetch --force` accepts a reviewed change.
  - The matrix opens on every model with at least 5 headline scores (391 of 864 on 2026-12-09) × the 40 benchmarks with the most models, not about 60 × 40: virtual rendering keeps it fast, and the threshold is a filter the reader can change.
  - Matrix filters differ from the plan's list: a category filter instead of a per-benchmark picker; a release-date lower bound instead of a range; per-score configurations in the click-through provenance dialog instead of a "show configurations" toggle.
- Plan items that wait for later milestones (found by the plan audit of 2026-12-09):
  - The source of `release_date` per model (only Epoch supplies release dates so far).
  - `llmbench aliases-suggest` (fuzzy alias suggestions with hard guards; `rapidfuzz` is installed for it): build it when the unresolved list outgrows manual review.
  - A failed source's status drops its `notes` and `forced` fields; source CSVs are rewritten in full on any data change (per-row `fetched_at`/`source_as_of`). Both found during M3, not yet fixed.
  - Benchmark quality flags, saturation and Epoch's `hidden` flag: M6. `docs/` and the generated `licensing.md`: M9.
  - M8: keep OpenRouter usage (`rankings-daily`) out of the HF dataset's score tables; it is popularity, not a score (M4 review #15).
  - Use OpenRouter's `hugging_face_id` as an exact join key between listings and Epoch rows named after their weights (found in the M4 review; used once, as alias evidence).

## Context
The user wants the most used, most popular and most useful LLM benchmarks collected on one site. The project folder is empty; this is a new repo.

User decisions (AskUserQuestion, 2026-12-08):
- **Content:** a scores matrix plus a catalog. The matrix is models × benchmarks with provenance for every score. The catalog has one page per benchmark: what it measures, links, category, saturation, quality and popularity.
- **Research:** a light analysis written up as a technical report, plus a Hugging Face dataset. Not the full preregistration-and-paper pipeline.
- **Refresh:** a static GitHub Pages site rebuilt by a daily GitHub Actions job.
- **Keyed sources:** included now.

Why build it: existing aggregators each fall short in one of four ways.
- They mix self-reported and independent scores without labelling them (BenchLM, llmleaderboard.com).
- They don't publish their formula (llm-stats).
- Their data isn't open (Artificial Analysis).
- They cover a narrow set (Open LLM Leaderboard, retired 2025-03).

Novelty: an open-data, open-code aggregator with these properties:
- per-score provenance (who ran it, which settings, which license);
- explicit labels for self-reported versus independent scores;
- a reproducible benchmark-popularity index;
- an honest cross-benchmark analysis.

## Research already done (written into `reports/` in M0, with links)
**Prior art.** Each existing aggregator, with its known problem:
- Epoch AI Benchmarking Hub plus ECI: an IRT model ([arXiv 2512.00193](https://arxiv.org/abs/2512.00193), [eci-public](https://github.com/epoch-research/eci-public)). CC BY 4.0, about 100 benchmarks, mixes its own runs with reported scores.
- Artificial Analysis Intelligence Index v5: 9 evals, closed data.
- llm-stats: no published formula, and its data repo is deprecated.
- BenchLM: 49% of its results are self-reported.
- llmstiger: a z-score composite.
- modelgrep: matches models across sources by ID only, which is good practice.
- The HF Open LLM Leaderboard (retired) was replaced by the Hub "Eval Results" system (`.eval_results`).
- Papers with Code shut down on 2025-07-24.

**Methodology literature:**
- Zhang & Hardt ([2405.01719](https://arxiv.org/abs/2405.01719)): aggregate rankings are unstable when benchmarks are diverse.
- Vote'n'Rank ([2210.05769](https://arxiv.org/abs/2210.05769)): compares rank-aggregation rules.
- Observational scaling laws ([2405.10938](https://arxiv.org/abs/2405.10938)): PC1 of benchmark scores explains about 80% of variance.
- Matrix completion ([2606.24020](https://arxiv.org/abs/2606.24020)): the score matrix is roughly rank 2.
- Construct validity ([2511.04703](https://arxiv.org/abs/2511.04703)).
- Benchmark Agreement Testing, BAT ([2407.13696](https://arxiv.org/abs/2407.13696)).
- Saturation ([2602.16763](https://arxiv.org/abs/2602.16763)).
- Contamination, GSM1k ([2405.00332](https://arxiv.org/abs/2405.00332)).
- Epoch's analyses of self-reported versus independent scores.

**Data sources verified 2026-12-08:**

| Tier | Source | Endpoint | License / note |
|---|---|---|---|
| A (MVP) | Epoch AI | `https://epoch.ai/data/benchmark_data.zip` | CC BY 4.0. About 95 CSVs, model and benchmark metadata, and ECI scores. `*_external.csv` files keep the upstream license. |
| A (MVP) | LMArena | HF `lmarena-ai/leaderboard-dataset`, configs text/webdev/vision/search/document/agent, split `latest` | CC BY 4.0. The website's terms ban scraping, so use the HF dataset only. |
| A (MVP, keyed) | OpenRouter Data API | `/api/v1/benchmarks`, `/api/v1/datasets/rankings-daily`, plus `/api/v1/models` (public) | CC BY 4.0. Requires the citation "Source: OpenRouter (openrouter.ai/rankings), as of <meta.as_of>", and AA must be credited for the AA indices. Limits: 30 requests/min, 500/day. |
| A | METR time horizons | `metr.org/assets/benchmark_results_1_1.yaml` | License unclear: attribute and leave out of the HF dataset. |
| A | τ²-bench | `sierra-tau-bench-public.s3.../submissions/manifest.json` | |
| A | Vectara hallucination | HF `vectara/results` | Apache-2.0 |
| A | Every Eval Ever | HF `evaleval/EEE_datastore` | Use last, only to fill gaps; needs deduplication. |
| B | SWE-bench | `leaderboards.json` in the SWE-bench site repo | CC BY-NC: site only, not in the HF dataset. |
| B | HF Community Evals | `/api/datasets/{id}/leaderboard` | Label as self-reported. |
| B | HELM capabilities | JSON on GCS | |
| B | LiveBench | raw GitHub CSV | |
| B | GAIA | HF `results_public` | |
| B | SWE-rebench | HF dataset | CC BY 4.0 |
| C (frozen, shown as "historical") | Aider polyglot, BFCL, EvalPlus, LiveCodeBench, AlpacaEval, Open LLM Leaderboard v2, BigCodeBench | | |
| D (never fetched) | ARC Prize, Scale SEAL (HLE, SWE-bench Pro) | | Their terms forbid automated collection. Use Epoch's `*_external` mirrors instead. |

**Artificial Analysis direct API.** I checked the AA [data-api pricing table](https://artificialanalysis.ai/data-api): the free tier is "Internal use only with attribution", and redistribution needs a commercial license. So there is no direct AA adapter. AA indices reach the site legally through OpenRouter's CC BY endpoint, with AA credited.

## Key design decisions
- **Python:** a uv package named `llmbench` (`uv init --package`, Python 3.14 (locally installed; all deps ship 3.14 wheels), local `.venv`), with one CLI: `llmbench <phase>`. `pipeline.py` is the only orchestrator. It calls the phase modules fetch → resolve → validate → merge → popularity → analysis → export.
- **Libraries:** pandas, pyarrow, pydantic v2 (the only schema language), httpx, pyyaml, python-dotenv, huggingface_hub, rapidfuzz, numpy, scipy, matplotlib and jinja2. Dev tools: pytest and ruff. No scikit-learn (PCA is a numpy SVD), no database, no pandera.
- **Adapters:** each one splits `fetch()` (I/O only, writes the raw payload) from `parse()` (a pure function returning ScoreRow columns). Tests run `parse()` on committed fixtures and never touch the network.
- **Failure isolation:** each source's last-good parsed CSV is committed in `data/sources/<id>.csv`. If a fetch fails or a gate rejects it, yesterday's file stays.
- **Canonical model ID:** an OpenRouter-style `org/model`. Snapshot, reasoning effort, scaffold and provider are separate columns and never merged into the ID.
- **No fuzzy auto-merges.** rapidfuzz only suggests aliases. Accepted aliases go into a reviewed `config/model_aliases.yaml`, and a test enforces this.
- **Site:** Astro 7 static output with plain TypeScript islands, Tabulator 6.7 for the grids, and Observable Plot 0.6 for interactive charts. Analysis figures are matplotlib SVG from Python, reused by the report and the site.
- **Numbers:** every number on the site and in the report comes from generated JSON or CSV. Templates contain no literal numbers. `llmbench build` regenerates every table and figure.

## Repo layout
```
config/      settings.yaml (thresholds, weights, seed) · benchmarks.yaml (catalog ~125, links, paper IDs, per-source aliases, flags)
             models.yaml (manual additions) · model_aliases.yaml (reviewed) · lab_releases.yaml (popularity signal S1, cited URLs)
src/llmbench/ pipeline.py settings.py log.py io.py http.py schema.py catalog.py
             sources/{base.py, epoch.py, lmarena.py, openrouter.py, ...one file per source}
             fetch.py naming.py resolve.py validate.py merge.py popularity/{signals,compose,flags}.py
             analysis/{stats,coverage,correlation,factors,saturation,gaps,stability,figures}.py
             export_site.py export_hf.py report.py
data/        raw/ (gitignored; CI artifact) · sources/*.csv · registry/ · status/sources.json · popularity/ · processed/ (committed)
site/        Astro project (generated JSON not committed)
tests/       fixtures/<source>/ (trimmed real payloads) · golden/alias_cases.csv · test_*.py
reports/     literature-review.md state-of-the-art-review.md preregistration.md plan.md progress.md
             technical-report.md (generated from templates/) figures/ reviews/ experiments/
docs/        architecture.md data-schema.md adding-a-source.md entity-resolution.md methodology.md licensing.md (generated)
logs/        timestamped logs (gitignored)
.github/workflows/ ci.yml refresh.yml deploy.yml
```
Housekeeping files:
- `.env.example`: `OPENROUTER_API_KEY`, `HF_TOKEN`, optional `S2_API_KEY`, `HF_DATASET_REPO`, `LLMBENCH_DISABLE`, `LLMBENCH_FORCE_FAIL`.
- `.gitattributes`: `eol=lf`, so CSV and JSON outputs are byte-stable.

## Core schema (`schema.py`)
- **scores**: one row per reported measurement.
  - Identity: `score_id` (a hash), `source_id`, `raw_model`, `raw_benchmark`, `model_id`, `benchmark_id`.
  - Value: `value` in the canonical unit; adapters convert explicitly, e.g. Epoch fractions ×100. Uncertainty: `stderr`, `ci_low`, `ci_high`, `n_samples`.
  - Who ran it: `run_by` is one of developer, maintainer, third_party or community, plus `evaluator`, `verified` and `upstream_source` (the key for removing mirror duplicates).
  - Settings: `snapshot`, `reasoning_effort` (an enum), `scaffold`, `tools`, `pass_k`, `benchmark_version`.
  - Dates and provenance: `eval_date`, `source_as_of`, `fetched_at`, `source_url`, `license`, `attribution`, plus `extra` (JSON).
- **cells**: one headline score per (model, benchmark).
  - Headline rule: independent beats self-reported, then the highest effort, then the latest date. As implemented, more tie-breakers sit between effort and date (preregistration Amendment 2).
  - Also stores `pct_within` (percentile within the benchmark), `headroom_frac`, `n_reports`, `conflict`, `not_independent` and `tie_broken` (M2 review: a hash-decided headline between different values is flagged).
- **models**: id, display name, org, family, `release_date` (+ which source supplied it), open_weights, params, OpenRouter slug, known names.
- **benchmarks**: id (each version gets its own ID), name, family, category, description, metric, unit, `higher_is_better`, `chance`, `ceiling`, the links, `superseded_by`, quality flag (from Epoch Benchmark Reviews), aliases, and generated fields (saturated, frontier, n_models).
  - Categories: Epoch AI's 13 benchmark domains (primary = first listed), plus `human-preference`, `factuality` and `composite-index` (AA indices, ECI). Composite indices are kept out of all analyses. See preregistration Amendment 1.
- **sources**: static metadata lives on the adapter class, so it is defined once: license, attribution template, terms URL, tier, cadence, `run_by`, `redistribute`. Runtime status goes to `status/sources.json`.
- **popularity**: signals S1–S5, recency, per-signal percentiles, composite score, rank.
- **model_usage**: OpenRouter token rankings. Labelled as usage, never as quality.

## Entity resolution (`naming.py`, `resolve.py`)
1. **Normalize the raw name:** lowercase, strip provider prefixes, collapse separators. Regexes pull out snapshot (`-2025-08-07`, `-0613`), effort (`_high`, `-thinking-32k`, `xhigh`) and scaffold (`_sierra_…`, `+ OpenHands`).
2. **Look it up, in order:** a source-scoped alias, then a global alias, then the canonical key index. The index is built from OpenRouter `/models` slugs, Epoch `model_metadata.csv` names, and LMArena names.
3. **Guards against wrong merges:**
   - A key that maps to more than one model counts as unresolved and is reported.
   - The fuzzy suggestion tool (`llmbench aliases-suggest`) applies hard guards first: numeric tokens must match (4o ≠ 4, 3.1 ≠ 3.5), size tokens must match (8b ≠ 70b), and the org must match.
   - Unresolved rows go to `unresolved_models.csv`, never into the matrix.
4. **Detectors after the fact:** conflict flags (independent reports that disagree by more than a threshold), resolution-rate drop warnings, and a golden test set of about 60 hard name cases.
5. **Benchmarks** are matched only through explicit aliases in `benchmarks.yaml`.

## Site (Astro, `base: '/countless-llm-benchmarks-on-one-place'`, all links via `import.meta.env.BASE_URL`)
**Pages:**
- `/`: plain-language intro, generated counts, top benchmarks by popularity, recent models, source health.
- `/matrix`: a Tabulator grid with frozen model columns and virtual rendering.
  - Filters: category, benchmark, source, org, open weights, date range, minimum coverage.
  - Toggles: include self-reported, raw versus within-benchmark percentile, show configurations.
  - Default view: the top ~60 models × top ~40 benchmarks.
- `/benchmarks` (catalog) and `/benchmarks/[id]`:
  - The catalog shows each benchmark's description, metric, chance and ceiling, links and badges.
  - Each page has a popularity breakdown (a dot plot), the full leaderboard with provenance, a frontier-over-time chart with the ceiling line, and the licenses that apply.
- `/models` and `/models/[org]/[model]`: scores by category, a percentile dot plot, all configurations, self-reported versus independent pairs, and the OpenRouter usage trend with its citation.
- `/analysis`, `/report`, `/sources` (license, attribution, status, staleness and resolution rate per source), `/about` (methodology, how to cite, takedown policy), `/data` (CSV/JSON downloads and the HF link).

**Charts, avoiding graph crimes:**
- Matrix colour is the within-benchmark percentile, in a single-hue colourblind-safe palette. Missing cells are blank, never zero (hatching dropped in M2: the dataviz guidance reserves texture for accessibility).
- Self-reported scores are marked with an asterisk and italics.
- The correlation heatmap uses a diverging scale fixed at −1..1. Pairs with n < 15 are left blank, and n is shown on hover.
- The saturation chart uses small multiples by category.
- Every score has a provenance tooltip: value ± stderr, who ran it, date, effort, scaffold, license, link, and "+N reports".
- An Attribution component builds the citation lines from the source metadata of the data shown on each page.

**JSON split:**
- Build-time JSON is used to prerender roughly 1,600 model and benchmark pages.
- Runtime files: `matrix.json` (columnar, dictionary-encoded, with a 1.5 MB budget enforced by a test), `meta.json`, `summary.json`, `analysis/*.json`, and `provenance/<benchmark>.json` (loaded lazily when a cell is clicked).

## GitHub Actions
- **`ci.yml`** (pull requests): `uv sync --locked`, `ruff`, `pytest -m "not live"`, an offline `llmbench build` from the committed data, `export-site`, `npm ci && npm run build`.
- **`refresh.yml`** (cron daily at 04:23 UTC, plus manual dispatch with inputs `only`, `force_fail`, `accept_drop`):
  - Runs `llmbench refresh`: fetch, then popularity signals only if they are more than 7 days old, then build.
  - Runs the data-invariant tests, uploads logs and raw data as an artifact, and writes a job summary from `sources.json`.
  - If anything changed, it commits `data/` and `reports/` directly to `main`. This is a deliberate bot exception to the feature-branch rule.
  - It then calls `deploy.yml` (`needs:`, because pushes made with `GITHUB_TOKEN` don't trigger other workflows) and `publish-hf` when the data changed.
- **`deploy.yml`**: `upload-pages-artifact` then `deploy-pages`. Triggers: `workflow_call`, `workflow_dispatch`, and pushes to `main`.

**Gates:**
- **Per source** (a failure keeps last-good):
  - the schema is valid;
  - rows are at least 70% of last-good;
  - at most one benchmark disappears;
  - values are in range for the unit (catches unit mistakes like 0–1 versus 0–100);
  - no duplicate `score_id`;
  - added after the M1 review: no catalog benchmark disappears; a benchmark with at least 20 rows keeps at least 70% of them; per-benchmark values shift by at most ×0.5–×2; at most 5% of matched rows change `run_by`.
- **Global** (a failure means no commit and no deploy): merged cells are at least 70% of the previous build, and an MVP source succeeded within the last 7 days.
- **Staleness:** the site shows a badge on any source that is more than 7 days stale.

**Secrets:** `OPENROUTER_API_KEY` and `HF_TOKEN` (fine-grained, limited to the dataset repo). The workflow uses the built-in `GITHUB_TOKEN` for the GitHub stars API.

## Popularity index (`popularity/`)
**Signals:**
- **S1, lab adoption (weight .35).** `config/lab_releases.yaml` is hand-curated: about 40 release posts and model cards from 2025–26, from about 10 labs, each with its URL. S1 counts the distinct labs and releases that report each benchmark.
- **S2, third-party coverage (.20):** the number of models scored, across the ingested sources.
- **S3, citations per year (.20):** Semantic Scholar batch API, with OpenAlex as fallback. Canonical paper IDs are pinned by hand.
- **S4, HF dataset downloads (.10).**
- **S5, GitHub stars (.05).**
- **Recency (.10).**

**Composite:** take each signal's percentile rank among benchmarks that have it. Then take the weighted mean over the signals available, multiplied by (0.8 + 0.2 × the share of total weight that is available).

**Flags:**
- **Saturated:** the frontier score is within 5 points of the ceiling, or Epoch's `superseded_by` is set.
- **Flawed:** from Epoch Benchmark Reviews.

**Checks:**
- A sensitivity analysis perturbs the weights (Dirichlet) and reports Kendall τ in the report.
- Each benchmark page shows the per-signal breakdown.
- Known caveat: S2 is partly circular, because it depends on which sources we ingest.

## Light analysis + technical report (`analysis/`, preregistered)
Before any analysis runs, `reports/preregistration.md` gets committed and pushed. It sets out:
- the hypotheses;
- the primary metrics;
- the analysis plan;
- what result would falsify each hypothesis.

**Settings:** seed 20261208. Bootstrap B=1000. Analyses use independent scores only by default. Parametric methods use logit((v−chance)/(ceiling−chance)), z-scored per benchmark.

| Hypothesis | Method | Falsified if |
|---|---|---|
| H1: one general factor dominates | Greedy complete-case sub-matrix (≥30 models × 8 benchmarks, otherwise reported as "insufficient"). PCA by SVD with bootstrap CIs. Number of factors from Horn parallel analysis. Robustness: a second sub-matrix and a post-2025 subset. | PC1 variance explained has a 95% CI below 50% |
| H2: within-category correlation beats cross-category | Pairwise Spearman ρ (n ≥ 15) with bootstrap CIs. Partial ρ controlling for release date, because everything improves over time and that inflates ρ. | The CI on the difference (within − cross) includes 0 |
| H3: developer self-reports exceed independent scores | Pairs matched on model, benchmark and version. Median difference with bootstrap CI, Wilcoxon test, Bland–Altman plot, per-org breakdown with Holm correction. Sensitivity: only pairs where effort matches. | The CI includes 0 |
| H4: composite rankings are unstable | Core set of unsaturated, popular benchmarks. 90% rank intervals from bootstrap. Leave-one-benchmark-out Kendall τ_b. External τ against Epoch ECI (`eci_scores.csv`, not reimplemented) and LMArena Elo. | All leave-one-out τ_b ≥ 0.9 |

**Descriptive outputs:**
- **Coverage:** matrix density and the overlap matrix. This comes first, because coverage limits everything else.
- **Saturation:** frontier over time, time to saturation, and the spread among the top-10 models.
- **Evaluator agreement:** Kendall τ where two independent evaluators exist. This also calibrates the conflict threshold.

**Report:**
- `report.py` renders `reports/technical-report.md` from a jinja2 template plus the analysis JSON. A PDF is optional, via pandoc.
- It includes the abstract, methods, results tables, figures, limitations, and positive and negative results.
- Author: Libor "Burny" Burian, Hypercurious Lab, burian.lib@gmail.com, dated. An AI-authorship statement goes at the end of the report only, not in the README.

**Analysis self-tests on synthetic data:**
- a rank-1 matrix gives PC1 ≈ 100%;
- an injected +3 pp self-report bias is recovered, with a CI that contains 3;
- a duplicated benchmark gives leave-one-out τ = 1.

## Milestones
Each milestone runs: feature branch → tests written first → PR → CI green → merge (merge commit since M1, to keep stacked branches consistent). Then update `progress.md` and `plan.md`, add a review in `reports/reviews/`, and add `experiments/` entries for the analysis runs.

| # | Scope | Verification |
|---|---|---|
| M0 | Write `.gitignore` (`.env`, `.venv`, `logs/`, `data/raw/`, site build output) first, then `git init`; `gh repo create BurnyCoder/countless-llm-benchmarks-on-one-place --public`. `uv init --package`. Settings, logging, IO, CLI stubs, ruff, pytest, `ci.yml`. Write `literature-review.md`, `state-of-the-art-review.md`, `plan.md` and `preregistration.md` from the research above. README skeleton. Push. | `uv run pytest` passes; `llmbench --help` works; CI green |
| M1 | `schema`, `sources/base`, `http`, `fetch` isolation, Epoch adapter (fixture zip covering `mean_score`, HLE `Accuracy`, an `*_external` file and the metadata CSVs). `catalog-seed` drafts `benchmarks.yaml`, then hand-curate it. | Fixture tests pass. Live `fetch --only epoch`. Spot-check 5 values against epoch.ai. With `LLMBENCH_FORCE_FAIL=epoch`, the last-good data survives. |
| M2 | `naming`, `resolve`, `validate`, `merge`, `export_site`. Astro pages: matrix, benchmark, model, sources, about. | Golden alias tests. Two builds are byte-identical. Size-budget test passes. `npm run build` works. Check 3 tooltips in the browser pane against the CSV. |
| M3 | `deploy.yml`, `refresh.yml`, gates, job summary. Enable Pages via `gh api` (source: GitHub Actions). | Manual dispatch puts the site live. A second dispatch makes no commit. `force_fail` marks the source failed and the site still deploys. |
| M4 (MVP) | LMArena adapter (`latest` split, overall only). OpenRouter `/benchmarks`, `/rankings-daily` and `/models`. Alias review, conflict flags, Attribution component. | The top 100 LMArena text models are resolved or explicitly ignored. A test confirms no fuzzy auto-merge code path. The built HTML carries the OpenRouter citation with `as_of` and credits AA. |
| M5 | Remaining adapters: Tier A (METR, τ², Vectara), Tier B, Tier C (frozen), and EEE last, for gaps only. | Per adapter: fixture test, live smoke test, resolution report. Mirror-deduplication test: an Epoch external row plus the direct source give one headline score with `n_reports=2`. |
| M6 | Popularity signals S1–S5, composite score, saturation and quality flags, catalog UI. | A hand-computed test case with 4 benchmarks. Weight sensitivity analysis. Manual review of the top 20. |
| M7 | Analysis modules, figures, report, `/analysis` and `/report` pages. | Synthetic self-tests pass. `llmbench build` regenerates everything. Independent review (subagent) written to `reports/reviews/`. |
| M8 | HF dataset `BurnyCoder/countless-llm-benchmarks`: parquet configs and a generated card listing each source's license and attribution. Add it to the user's HF collection for this research. Upload only when the data hash changes. | `pd.read_parquet("hf://datasets/...")` works. A test confirms no rows with `redistribute=False` (so no SWE-bench, METR or non-permissive Epoch external rows). |
| M9 | README: layman and expert explanations, a mermaid architecture diagram, data flow, features, how-tos, a TODO list, and a screenshot of the site. Also `docs/`, the generated `licensing.md`, a final fact-check pass, and the final review. | README claims are checked against the code and data. Links are checked. |


## Risks and mitigations
- **Licensing:**
  - Licensing behaviour comes from adapter metadata, and both `/sources` and `licensing.md` are generated from it.
  - Tier D sources are never fetched.
  - No AA data except through OpenRouter.
  - LMArena only through its HF dataset.
  - CC BY-NC and unclear-license data are shown on the site with attribution but left out of the HF dataset.
  - Code is MIT. Our own catalog and analysis are CC BY 4.0. A takedown policy goes on `/about`.
- **Name-matching errors:** no automatic merges, hard guards, collisions treated as unresolved, a golden test set, conflict flags, and resolution-rate monitoring.
- **Upstream schema drift:** explicit column maps, pydantic validation that fails loudly, last-good data kept, status badges. Epoch's zip is the biggest dependency.
- **Misleading comparisons:** the headline rule is shown in tooltips; benchmark versions are never merged; raw scores are never averaged across benchmarks; self-reported scores are marked and excluded from the analysis by default.
- **Scheduled workflow switched off after 60 inactive days:** the daily data commits keep the repo active. This is documented.
- **Windows versus Linux nondeterminism:** LF line endings, fixed float formatting, sorted output, and a determinism test.

## Verification (end to end)
1. `uv run pytest` passes: unit tests, fixture tests, golden alias tests, synthetic analysis tests, data invariants, and size budgets.
2. `uv run llmbench refresh` runs locally with the key in `.env`. Check the timestamped logs in `logs/` for errors and for the per-source status table.
3. `uv run llmbench build && cd site && npm run build && npm run preview`, then check the pages in the browser pane:
   - matrix filters and toggles;
   - a provenance tooltip matching its source CSV row;
   - benchmark and model pages;
   - attribution lines;
   - nothing printed as `undefined` or `NaN`.
4. Manual dispatch of `refresh.yml` on GitHub: the live site updates, and a forced failure keeps last-good data.
5. Load the HF dataset with pandas, and confirm the card's license table matches `/sources`.
6. Spot-check 10 random headline scores against the upstream leaderboards and record them in `reports/progress.md`.
