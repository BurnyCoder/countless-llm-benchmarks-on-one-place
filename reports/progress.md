# Progress log

The newest entry is at the top. Each entry answers four questions: what is done, what is in progress, what comes next, and what has gone well or badly so far.

## 2026-12-09: M1 review fixes

**Overall status:** M0–M2 are merged (PRs #1 and #2), and these fixes are merged too (PR #3). An independent review of M1's ingestion layer
(`reports/reviews/2026-12-09-m1-review.md`) found 17 issues. 16 are fixed on `fix/m1-review`; one (Epoch's `hidden`
flag) is deferred to M6. 3 of 10 milestones are done, and M3 (deploy and daily refresh) is next. Nothing is
long-running. Counts come from `data/processed/summary.json`, `data/sources/epoch.csv` and the build log.

**Done:**
- **Fail closed.** A format break in any Epoch file now fails the whole source, which keeps yesterday's data. Breaks
  covered: a missing score column, a missing `Model version`, percent values out of range, fractions in a 0–100 file,
  a broken registry join. Before, the broken file was dropped and the rest published.
- **New per-source gates** (`validate.py`, thresholds in `config/settings.yaml`):
  - no catalog benchmark may disappear;
  - a benchmark with at least 20 rows may lose at most 30% of them;
  - per-benchmark values may shift by at most ×0.5–×2;
  - at most 5% of matched rows may change `run_by`.

  `llmbench fetch --force` skips the comparison gates for a reviewed change and records `forced: true` in the status.
- **Run settings.** New `shots` column. `tools`, effort and scaffold are now read from upstream columns that were
  ignored before. The headline rule gains one step, the benchmark's usual shot setting (preregistration Amendment 2).
- **Units and chance levels** corrected for 3 and 4 benchmarks respectively (the review's Response table lists them).
- **Provenance.** No row points at the generic hub page any more (1,958 before). `Last updated` is no longer used as an
  evaluation date.
- **HTTP hardening:** size caps, a Retry-After cap, per-call headers kept off cross-host redirects, redacted errors.

**Effect on the build** (same 2026-12-08 raw download):

| | before | after |
|---|---|---|
| Score rows | 7,447 | 7,447 |
| Headline cells | 5,022 | 5,022 |
| Conflict cells | 23 | 17 |
| Tie-broken cells | 231 | 141 |
| Rows stating shots / tools | 0 / 0 | 1,046 / 67 |

173 headline values changed:
- Lech Mazur Writing (44) and DeepResearch Bench (24) are the unit fixes. Their values are now on the scale Epoch
  publishes (6.05–8.6 and 0.351–0.553).
- Most of the rest are classic benchmarks where the usual shot setting now decides: TriviaQA 15, BBH 12, MMLU 12,
  ARC (AI2) 11, GSM8K 10, HellaSwag 8.

**Verification:**
- 276 tests pass, and ruff is clean. `astro check` reports 0 errors, and the site builds 631 pages.
- In the browser pane, the MMLU leaderboard's top three show "5-shot" in the new Setting column, matching `cells.csv`
  (GPT-4o (Nov 2024) 88.1).
- The provenance dialog for DeepSeek-V3.2 · LMCA lists two reports with headline 28.82, as in `cells.csv`.

**What went badly:**
- The first label-suffix regex mislabelled a "no-thinking" run.
- Adding a column made yesterday's file unreadable.
- A new gate was blind to the very change that motivated it.

All three were caught before commit; `reports/experiments/learnings.md` has the details.

**Plan audit (after merging PR #3):** every M0–M2 deliverable and verification row in `reports/plan.md` was checked against the repository, not against earlier summaries. Gaps fixed: the About page now lists the new gates, and the README shows `fetch --offline` and `--force`. Deviations and items that wait for later milestones are now listed under Status in `reports/plan.md`.

**Next:** M3 (`deploy.yml`, `refresh.yml`, GitHub Pages).

## 2026-12-09: M2, entity resolution, headline cells, site

**Overall status:** M0 and M1 are merged (PR #1). M2 is implemented on `feat/m2-resolve-merge-site`; an independent review found 15 issues, which are addressed below. Once merged, 3 of 10 milestones are done. Nothing is long-running. All counts below come from `data/processed/summary.json`, `data/processed/*.csv` and the build log of `uv run llmbench build`.

**Done:**
- **Entity resolution** (`resolve.py`): 1,311 distinct (source, model name) pairs map to 541 canonical `org/model` ids. By method: source registry 1,083, row group name 226, normalized key 2. Unresolved: 0. There is no fuzzy matching; a key that matches two models is reported, not merged.
- **Headline cells** (`merge.py`): 7,447 reports become 5,022 cells (541 models × 84 benchmarks).
  - 680 are not independently run (developer-reported, or evaluator unknown).
  - 23 carry a conflict flag.
  - 231 are tie-broken: another report ties on every rule key with a different value.

  The headline rule never looks at the value (rule on the site's About page).
- **Build** (`llmbench build`): resolve → merge → global gate → `data/processed/` (committed) → site JSON. The global gate blocks publishing on a >30% cell drop or when no tier-A source succeeded within 7 days.
- **Site** (Astro 7.4.14, Tabulator 6.7.1, Observable Plot 0.6.19): 631 static pages, i.e. home, matrix, catalog, 84 benchmark pages, 541 model pages, sources, about. `astro check` reports 0 errors.
- **Tests:** 226 offline tests pass (including 72 golden-name tests).
- **Offline re-parse:** `llmbench fetch --offline` re-parses the newest local raw payload. A parser change can then be checked against the same data, and the re-parse never updates `last_success`.

**M2 verification (plan table row M2):**

| Check | Result |
|---|---|
| Two builds byte-identical | `test_two_builds_are_byte_identical`: two `llmbench build` runs in separate processes with `PYTHONHASHSEED` 1 and 2; every file under `data/processed/` and `site/` is identical. Across platforms, a fresh clone built in Linux (WSL, Python 3.14.10, pandas 3.1.2) gives the same MD5 as the Windows build for all six `data/processed/` files |
| Size budget | `matrix.json` is 0.18 MB, under the 1.5 MB budget. The page JSON (`benchmarks.json` 1.95 MB, `models.json` 1.76 MB) is used only at build time |
| `npm run build` | 631 pages; no page contains a visible `undefined`, `NaN` or `null` (grep over `site/dist`) |
| Tooltip 1 vs `cells.csv` | GPT-6.2 Sol × ARC-AGI-1: site shows 97.5%, percentile 91, independent, effort max, "several reports"; CSV: 97.5, 91.3, maintainer, max, 5 reports. The provenance dialog lists the 5 reports and marks the max-effort one as headline |
| Tooltip 2 vs `cells.csv` | Llama 2-70B × WinoGrande: site shows 80.2 in italics, percentile 79, not independent, effort not stated; CSV: 80.2, 79.2, run_by unknown, 1 report. All three cells are unchanged after the review fixes |
| Flags vs `cells.csv` | GSM8K page: the 4 rows with a conflict badge (davinci-002, MPT-30B, Falcon-40B, Llama 2-70B) are exactly the 4 GSM8K conflict cells in the CSV |
| Golden alias tests | `tests/golden/alias_cases.csv`: 71 hard names (50 resolved against the real Epoch registry, 21 parsed field by field), checked by `tests/test_golden_aliases.py`. Expectations come from model release histories, not from resolver output. Negative control: two deliberately wrong expectations both failed. All 71 pass |
| Matrix filters | Open-weights and release-date filters added. In the browser, the counts (303 all; 138 open; 141 not open; 182 released from 2025-01-01) equal an independent pandas count over `cells.csv`/`models.csv` |

**Fixed while inspecting flagged cells.** These fixes were post hoc, made during development and before any analysis:
- **Conflict flags fell from 63 to 24.** The flags pointed at configuration differences, not evaluator disagreements:
  - Aider's edit format (diff/whole) is now recorded as the scaffold.
  - Thinking budgets (1K vs 16K) are part of the configuration key.
  - Epoch's "with fallback" runs are labelled as a variant.
  - Reasoning effort is read from labels such as "Claude Opus 4.6 (120K, Max)" when the model version only states a budget.
- **Wrong homepage links.** For 19 Epoch registry entries marked "model-developer", `homepage_link` points at the report the scores came from. For example, ANLI linked to the Phi-3 report. These links are dropped; the original papers of 17 classic benchmarks were added after checking each title with the arXiv API.

**Independent review** (`reports/reviews/2026-12-09-m2-review.md`, response table at its end). The review re-implemented the headline rule and matched all 5,022 cells. It also found problems in the inputs and the labels. All fixes were checked by an offline re-parse of the same raw download:
- **Run-by defaults:** rows without a usable link no longer default to "maintainer". 321 rows changed and 39 more headline cells are marked not independent.
- **Reasoning effort:** explicit "reasoning off" no longer beats an unstated (default) configuration, and runs labelled "Thinking" no longer rank as unknown.
  - 56 headline values changed in total: 49 from reasoning-off to default runs (e.g. MiniMax-M3 GPQA Diamond 81.3 → 90.9), 5 from the "Thinking" labels, and 2 from the run-by fix.
  - Earlier commit messages on this branch quote 375 run-by rows, 51 headline changes and 233 ties. Those were taken before the final parser was applied; the numbers here are final.
- **Flags:** tie-broken cells are flagged instead of hidden.
- **Security:** a latent HTML injection through Tabulator headers is fixed.
- **Open weights:** 116 models without access information now show "not stated" instead of "closed".

**Known issues, carried forward:**
- **Canonical groups are inherited from Epoch.**
  - `gemini-exp-1206` is grouped with Gemini 2.0 Flash (Dec 2024).
  - `Llama-2-70b-chat` and the base `Llama-2-70b-hf` share "Llama 2-70B".
  - The conflict flag surfaces some of these merges (SimpleBench, GSM8K); a reviewed alias override is the planned fix.
- **Ties between reports with equal metadata.**
  - 231 cells are decided by `score_id`: deterministic, but arbitrary. They are flagged `tie_broken`.
  - Example: Llama 2-70B on GSM8K has two HELM-classic rows with the same URL and no distinguishing metadata (13.3 and 48.4). The headline is 13.3; the cell is flagged both as a conflict and as tie-broken.
  - Ties are most common on classic benchmarks compiled from papers (MMLU 21, TriviaQA 20, BBH 19).
- **Unknown organization:** 103 of 541 models have org `unknown`, because Epoch has no organization for them.
- **Effort not stated:** 2,965 of 5,022 cells have no stated reasoning effort.
- **Missing cells are blank, not hatched.** The dataviz guidance treats texture as an opt-in accessibility channel, not decoration.
- **Bundle size:** the matrix script is 461 KB before compression (full Tabulator build); a modular import would shrink it.

**Next:** act on the independent review (`reports/reviews/2026-12-09-m2-review.md`), open and merge the M2 PR, then M3: `deploy.yml`, `refresh.yml`, and enabling GitHub Pages.

## 2026-12-08: M1, schema, fetch isolation, Epoch adapter

**Overall status:** M0 is done and M1 is finishing (2 of 10 milestones). Nothing is long-running.

**Done:**
- **Schema:** a 32-column canonical score schema (`schema.py`). Pydantic rows reject unknown fields, non-finite values and out-of-range values per unit (percent 0–100, Elo, minutes, raw score).
- **Fetch isolation:** `fetch.py` keeps each source's last-good CSV whenever a fetch fails, a gate rejects the data, or the source is switched off with `LLMBENCH_FORCE_FAIL`.
- **Epoch AI adapter:** 7,447 score rows across 83 benchmarks plus the Epoch Capabilities Index, and a 1,284-row model registry (`data/registry/epoch_models.csv`).
- **Benchmark catalog:**
  - `config/benchmarks.yaml` has 84 curated entries, seeded by `llmbench catalog-seed`.
  - Each entry is joined to Epoch's machine-readable registry (`data/registry/epoch_benchmarks.csv`, from `epoch.ai/data/benchmarks.json`), which supplies titles, descriptions, links, chance and ceiling. 84 of 84 benchmarks joined.
  - Categories follow Epoch's 13 domains (preregistration Amendment 1).
- **Tests:** 84 offline tests, all passing, run against a trimmed real fixture zip and registry.

**Live checks (2026-12-08):**

| Check | Result |
|---|---|
| Live `fetch --only epoch` | 7,447 rows written |
| Second fetch | Logged "unchanged upstream"; file md5 unchanged |
| `LLMBENCH_FORCE_FAIL=epoch` | Status `failed`; `data/sources/epoch.csv` byte-identical; `last_success` and `rows` preserved |

**Spot-check against the published leaderboards.** Each value was read off the live site on 2026-12-08 and compared with the parsed `data/sources/epoch.csv`.

| Benchmark | Source of truth | Checked | Result |
|---|---|---|---|
| GPQA Diamond | [epoch.ai/benchmarks/gpqa-diamond](https://epoch.ai/benchmarks/gpqa-diamond) "Leaderboard" tab | Top 20 rows: order, value, ± | 20/20 match to the displayed 0.1 pp. The site's "±" equals our `stderr` (for example GPT-6.2 Astra (max): 96.8% ±1.2% on the site, 96.84 with se 1.23 in our data). |
| GPQA Diamond | Same page, header cards | "Highest score 97%", "351 models tested" | Match: our maximum is 96.84 and we have 351 distinct model versions. |
| Aider polyglot (Epoch `*_external` mirror) | Upstream [aider.chat/docs/leaderboards](https://aider.chat/docs/leaderboards/) | GPT-5 (high) 88.0, GPT-5 (medium) 86.7, o3-pro (high) 84.9, Grok 4 (high) 79.6 | 4/4 match the original leaderboard, so the mirror path keeps values intact. |

**Fix found by the spot-check:** some external rows have no source link of their own. Those rows had been keyed by the file stem (for example `aider_polyglot_external`), while their linked siblings were keyed by host (`aider.chat`). That would have split mirror deduplication. Now a row without a link inherits the file's host when every linked row in the file cites the same single host; files that cite several hosts keep the stem. Test: `test_linkless_row_inherits_single_file_host`.

**Known gaps, carried forward:**
- 788 of 7,447 rows (10.6%) have no Epoch display name, because the model is missing from `model_metadata.csv`. The resolver (M2) falls back to the raw name for these.
- Host aliases (`arena.ai`, `lmarena.ai`, `web.lmarena.ai`) need an upstream map before mirror deduplication in M5.
- `btf3_external` and `forecastbench_external` are skipped on purpose. BTF-3's pooled score is Brier-type (lower is better), a direction not modelled yet. ForecastBench's "Overall score" runs 46.0–66.6 with the best model highest, and what it measures exactly has not been verified. (Corrected 2026-12-09, M1 review finding 17.)

- Epoch review verdicts (Verified / Flawed / Not enough info) are not in `benchmarks.json`; extracting them is part of M6, the quality flags.

**Next:** the M1 PR, then M2 (entity resolution, merge, site export, Astro pages).

## 2026-12-08: M0, scaffold

**Overall status:** 1 of 10 milestones is in progress (M0). This is a build project, not a training run: there are no GPU jobs and nothing long-running to wait for.

**Done:**
- **Plan and research**
  - Plan approved; see [plan.md](plan.md).
  - Literature review: [literature-review.md](literature-review.md).
  - State-of-the-art review covering existing aggregators, verified data endpoints and licenses: [state-of-the-art-review.md](state-of-the-art-review.md).
  - Preregistration of hypotheses H1–H4, written before any data was aggregated: [preregistration.md](preregistration.md).
- **Licensing check:** we confirmed the Artificial Analysis free API is "internal use only" and does not allow redistribution. AA index values will therefore come only through OpenRouter's CC BY 4.0 Data API, with AA credited.
- **Repo scaffold**
  - uv package `llmbench` on Python 3.14.
  - Settings loader that reads only the keys the project needs from `.env`, prefers the process environment, warns about duplicated keys, and never logs secret values.
  - Timestamped logs in `logs/`.
  - Deterministic, atomic CSV and JSON writers.
  - CLI (`llmbench info`).
  - 15 offline tests.
  - CI: gitleaks secret scan, ruff, pytest.

**Next:** M1, covering the canonical schema, adapter base class, fetch failure isolation, and the Epoch AI adapter.

**Results so far:** there are no data results yet.
