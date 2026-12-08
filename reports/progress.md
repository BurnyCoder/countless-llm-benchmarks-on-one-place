# Progress log

The newest entry is at the top. Each entry answers four questions: what is done, what is in progress, what comes next, and what has gone well or badly so far.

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
- `btf3_external` and `forecastbench_external` are skipped on purpose: their scores are Brier-type (lower is better) and that direction is not modelled yet.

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
