# State-of-the-art review: LLM benchmark aggregators and machine-readable data sources

*Compiled 2026-12-08. Every number was observed on the linked page on that date, as reported by the review agents. **[U]** marks a claim that could not be confirmed against a primary source. Companion document: [literature-review.md](literature-review.md).*

## 1. Existing aggregators

| Aggregator | Coverage (2026-12-08) | How scores are combined | Open data / code | Weaknesses |
|---|---|---|---|---|
| [Epoch AI Benchmarking Hub](https://epoch.ai/benchmarks) + ECI | 102 benchmarks, 438 models on the hub page. The zip has 1,294 model versions. | ECI: Bayesian IRT ([arXiv 2512.00193](https://arxiv.org/abs/2512.00193)) | CSV/zip under CC BY 4.0; data taken from elsewhere keeps its license. ECI code is MIT ([eci-public](https://github.com/epoch-research/eci-public)). | Mixes Epoch's own runs with reported scores. |
| [Artificial Analysis](https://artificialanalysis.ai/methodology/intelligence-benchmarking) Intelligence Index v5.0.2 | Model count not stated [U] | 9 evaluations in 4 categories, 25% each. AA runs them itself; about 60% use private test sets since [v5](https://artificialanalysis.ai/articles/artificial-analysis-intelligence-index-v5) (Oct 2026). | Free API is internal use only; redistribution needs a commercial license ([data-api](https://artificialanalysis.ai/data-api), checked by us). | No CIs on the index; the composite changes between versions. |
| [llm-stats.com](https://llm-stats.com) | 462 models | Three benchmark tiers with minimum-coverage rules; no formula published ([methodology](https://llm-stats.com/methodology/llm-stats-score)) | Old GitHub data repo [deprecated](https://github.com/jonathanchaveztamales/llm-leaderboard); API with a free tier. | Self-reported scores allowed; formula unpublished. |
| [BenchLM](https://benchlm.ai) | 219 ranked out of 1,120 tracked | Fixed category weights (Agentic 25, Coding 25, Reasoning 20, Knowledge 15, Math 10, IF 5); no imputation ([methodology](https://benchlm.ai/methodology)) | CSV/JSON export | 49% of its 7,221 results are self-reported (these yield "Estimated" ranks). |
| [LLMs Tiger](https://llmstiger.com) | 941 models, 76 benchmarks | 50 + 10 × the weighted mean of capped z-scores, with shrinkage for models with few results ([methodology](https://llmstiger.com/methodology)) | Not stated | Composite of heterogeneous settings. |
| [modelgrep](https://modelgrep.com) | 346 models (196 with benchmark data) | No overall composite; domain percentiles; matching by ID only ([methodology](https://modelgrep.com/methodology)) | Not stated | Narrow benchmark set. |
| [llmleaderboard.com](https://llmleaderboard.com/) (redirect target of vellum.ai/llm-leaderboard) | 89 benchmarks | Each entry lists its setup | Not stated | Provider-reported and independent scores side by side. |
| [LiveBench](https://livebench.ai) | 28 models × 23 tasks (latest release 2026-06-25) | Mean over tasks | Results CC BY 4.0, code Apache-2.0 ([repo](https://github.com/LiveBench/LiveBench)) | Only comparable within one harness version. |
| [OpenRouter rankings](https://openrouter.ai/rankings) | Top 50 models per day | Token usage, not quality | Data API under CC BY 4.0 ([docs](https://openrouter.ai/docs/cookbook/administration/data-api)) | Measures popularity, not capability. |
| HF Open LLM Leaderboard | v2 retired 2025-03 (secondary sources [U]) | Mean of 6 benchmarks | HF dataset `open-llm-leaderboard/contents` | Frozen; open-weights models only. |
| [HF Community Evals](https://huggingface.co/docs/hub/eval-results) | 69 official benchmarks (beta, launched Feb 2026) | Per-benchmark boards; "verified" badge for HF Jobs runs | API | Mostly self-reported; work in progress. |
| Papers with Code | Shut down 2025-07-24; redirects to HF Trending Papers (secondary sources [U]) | — | Archive dumps | Gone. |
| [Kaggle Community Benchmarks](https://blog.google/innovation-and-ai/technology/developers-tools/kaggle-community-benchmarks/) | Launched 2026-01-14 | Users build and run their own evals | — | Not an aggregator of external leaderboards. |
| GitHub projects | e.g. [BenchmarkAggregator](https://github.com/mrconter1/BenchmarkAggregator) (8 models), [llm-leaderboard-csv](https://github.com/fboulnois/llm-leaderboard-csv) | Plain average or CSV export | MIT / MPL-2.0 | Small or single-source. |

**Gap this project fills.** We found no open-data, open-code aggregator that does all of the following:
- (a) keeps provenance for every score: who ran it, settings, license;
- (b) labels self-reported and independent scores explicitly, and analyses them separately;
- (c) publishes a reproducible benchmark-*popularity* index;
- (d) ships a preregistered statistical analysis with CIs.

The HF `.eval_results` schema ([docs](https://huggingface.co/docs/hub/eval-results)) and modelgrep's ID-only matching are the closest prior art for (a) and for entity resolution.

## 2. Machine-readable data sources (verified 2026-12-08)

**Tier A: reuse allowed, best value for effort**

| Source | Endpoint | Fields | License | Status |
|---|---|---|---|---|
| Epoch AI | `https://epoch.ai/data/benchmark_data.zip` | About 95 CSVs (one per benchmark) plus `model_metadata.csv`, `benchmark_metadata.csv` (`release_date`, `in_eci`, `superseded_by`, `score_ceiling`), `epoch_capabilities_index/eci_scores.csv`. Score column varies (`mean_score`; HLE uses `Accuracy`). | CC BY 4.0 ([terms](https://epoch.ai/benchmarks/use-this-data)); `*_external.csv` files keep their upstream license | Zip dated 2026-12-08 |
| LMArena | HF `lmarena-ai/leaderboard-dataset`; configs text, webdev, vision, search, document, agent; splits `latest` and `full` | `model_name, organization, license, rating, rating_lower, rating_upper, vote_count, rank, category, leaderboard_publish_date` | CC BY 4.0. The website's terms ban automated access, so we use the HF dataset only. | Updated 2026-12-05 |
| OpenRouter Data API | `/api/v1/benchmarks`, `/api/v1/datasets/rankings-daily` (key required); `/api/v1/models` (public) | `/benchmarks`: per-model AA indices, Design Arena, OpenRouter's own evals; `meta.as_of` | CC BY 4.0, with the citation "Source: OpenRouter (openrouter.ai/rankings), as of <meta.as_of>"; AA must be credited for AA indices | We verified 1,872 items covering 359 models on 2026-12-08 |
| METR time horizons | `https://metr.org/assets/benchmark_results_1_1.yaml` | p50/p80 horizon estimate with CI, `release_date` | No license found [U] | Q4 update 2026-11-20 |
| τ²-bench | `https://sierra-tau-bench-public.s3.us-west-2.amazonaws.com/submissions/manifest.json`, then one `submission.json` per entry | Per-domain `pass_1..4`, `reasoning_effort` | Repo MIT; no data license stated | Latest 2026-10-20 |
| Vectara hallucination | HF `vectara/results` | `hallucination_rate`, `factual_consistency_rate`, `answer_rate` | Apache-2.0 | Updated 2026-11-30 |
| Every Eval Ever | HF `evaleval/EEE_datastore` | One shared JSON schema | MIT card; upstream data keeps its license | 13,883 files |

**Tier B: usable with caveats**

| Source | Caveat |
|---|---|
| SWE-bench (`SWE-bench/swe-bench.github.io/master/data/leaderboards.json`) | **CC BY-NC 4.0**. Rows are agent + model systems. Newest Verified entry is 2026-02-26. |
| HF Community Evals (`/api/datasets/{id}/leaderboard`) | Self-reported; open-weight models only; some values look implausible. |
| HELM Capabilities (GCS JSON) | No `latest` alias, so pick the highest version; last release 2026-06-10; license not stated [U]. |
| LiveBench (raw GitHub `table_<date>.csv`) | Site repo has no license; latest release 2026-06-25. |
| GAIA (HF `gaia-benchmark/results_public`) | Rows are agent systems. |
| SWE-rebench (HF `nebius/SWE-rebench-leaderboard`) | CC BY 4.0; last update 2026-07-28. |

**Tier C: stale but clean (shown as "historical")**
- **Code:** Aider polyglot YAML (last commit 2025-10), EvalPlus `results.json`, LiveCodeBench JSON, BigCodeBench results.
- **Other:** BFCL `data_overall.csv`, AlpacaEval CSV, Open LLM Leaderboard v2.

**Tier D: never fetched (terms forbid automated collection)**
- **ARC Prize** ([terms](https://arcprize.org/terms)) and **Scale SEAL**, which includes HLE and SWE-bench Pro ([terms](https://scale.com/legal/terms)).
- **Alternative:** use Epoch's `*_external.csv` mirrors, with the upstream license recorded on each row.

**Artificial Analysis direct API.** Its own pricing table says the free tier is "Internal use only with attribution", and redistribution needs a commercial license ([data-api](https://artificialanalysis.ai/data-api); checked 2026-12-08). AA index values reach the site only through OpenRouter's CC BY endpoint, with AA credited.

## 3. Benchmark popularity signals (verified endpoints)

| Signal | Endpoint | Limits | Caveat |
|---|---|---|---|
| S1 lab adoption | None. A hand-curated list of 2025–26 release posts and model cards (`config/lab_releases.yaml`). | — | Changes fast. Anthropic's Nov 2026 [release post](https://www.anthropic.com/news/claude-fable-and-mythos-5-2) reports no MMLU, GPQA or SWE-bench Verified, and OpenAI [stopped reporting SWE-bench Verified](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/) on 2026-02-23. |
| S2 third-party coverage | Distinct models per benchmark in ingested sources | — | Partly circular, since it depends on which sources we ingest. |
| S3 citations | Semantic Scholar `POST /graph/v1/paper/batch?fields=citationCount,influentialCitationCount,year` (500 IDs per call); OpenAlex `counts_by_year` | Anonymous shared pool; a free key gives 1 req/s | Lifetime counts favour old benchmarks (MMLU 10.9k, HumanEval 13.3k), so we use citations per year. Some papers resolve to the wrong ID, so canonical IDs are pinned by hand. |
| S4 HF downloads | `GET /api/datasets/{id}?expand[]=downloads&expand[]=likes` (30-day downloads) | 500 calls per 5 min anonymous | Inflated by use as training data (GSM8K 1.69M/month); many frontier benchmarks have no HF dataset. |
| S5 GitHub stars | `GET /repos/{owner}/{repo}` | 60/h anonymous, 5,000/h with a token | Misleading for benchmarks inside large repos (Aider, gorilla, google-research). Only dedicated repos count. |

Why S1 gets the highest weight (figures from the review agents on 2026-12-08):

| Benchmark | Citations | HF downloads (30 d) | Models scored on Epoch | 2026 lab use |
|---|---|---|---|---|
| MMLU | 10.9k | 932k | 137 | essentially none |
| SWE-bench Verified | 5.4k (SWE-bench paper) | 191k | 33 | dropped by OpenAI |
| Terminal-Bench | 856 | no HF dataset | 60 | near-universal |

## 4. Licensing summary used by this project

| Source | Shown on site | Included in HF dataset |
|---|---|---|
| Epoch (own runs) | yes, with CC BY attribution | yes |
| Epoch `*_external` mirrors | yes, with upstream license label | only if upstream license is permissive |
| LMArena (HF dataset) | yes | yes (CC BY 4.0) |
| OpenRouter Data API (incl. AA indices) | yes, with OpenRouter citation and AA credit | yes (CC BY 4.0) |
| SWE-bench | yes (non-commercial site) | **no** (CC BY-NC) |
| METR | yes, with attribution, license "unspecified" | **no** until permission is confirmed |
| ARC Prize, Scale SEAL direct | **no** (never fetched) | **no** |
| Artificial Analysis direct API | **no** | **no** |
