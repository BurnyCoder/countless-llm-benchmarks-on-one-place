# Literature review: aggregating heterogeneous LLM benchmark results

*Compiled 2026-12-08 for the "Countless LLM Benchmarks on One Place" project. Every claim links to its source. Items marked **[U]** could not be confirmed against a primary source during the review and are kept only as leads. Companion document: [state-of-the-art-review.md](state-of-the-art-review.md), which covers existing aggregator sites and data sources.*

## Contents
1. [Rank aggregation across benchmarks](#1-rank-aggregation-across-benchmarks)
2. [Latent structure of benchmark scores](#2-latent-structure-of-benchmark-scores)
3. [Item response theory and capability indices](#3-item-response-theory-and-capability-indices)
4. [Pairwise-preference arenas](#4-pairwise-preference-arenas)
5. [Self-reported versus independent scores and evaluation settings](#5-self-reported-versus-independent-scores-and-evaluation-settings)
6. [Saturation and contamination](#6-saturation-and-contamination)
7. [Construct validity, agreement and leaderboard quality](#7-construct-validity-agreement-and-leaderboard-quality)
8. [Benchmark selection](#8-benchmark-selection)
9. [Entity resolution of model names](#9-entity-resolution-of-model-names)
10. [Implications for this project](#10-implications-for-this-project)

---

## 1. Rank aggregation across benchmarks

**Zhang & Hardt (2024), *Inherent Trade-Offs between Diversity and Stability in Multi-Task Benchmarks*** ([arXiv 2405.01719](https://arxiv.org/abs/2405.01719))
- Treats a multi-task benchmark as a voting system.
- Measures the "diversity" of a benchmark as 1 − Kendall's W (the coefficient of concordance among the task rankings), where *W* = 12·Σ / (n²(m³ − m)).
- **Finding:** the more diverse a benchmark, the less stable its aggregate ranking. For benchmarks that average scores, diversity and instability correlate at r = 0.96.
- **Arrow-style example:** adding an irrelevant fourth model flips the order of models 1 and 2.
- **Takeaway:** a composite ranking over diverse benchmarks is fragile. It should come with sensitivity analyses, such as leave-one-benchmark-out.

**Rofin et al. (2022), *Vote'n'Rank*** ([arXiv 2210.05769](https://arxiv.org/abs/2210.05769))
- Compares 8 social-choice aggregation rules for multi-task benchmarks.
- Copeland and Minimax skip pairs with missing scores, and Copeland was the most robust when scores were omitted.
- **Takeaway:** if a composite is shown at all, it should use a method that handles missing data, and averaging with missing values silently treated as zero is out.

## 2. Latent structure of benchmark scores

**Ruan, Maddison & Hashimoto (2024), *Observational Scaling Laws*** ([arXiv 2405.10938](https://arxiv.org/abs/2405.10938))
- **Low-rank structure:** over public models, PC1 of standardised benchmark scores explains about 80% of variance, and the top 3 components about 97%.
- **Downstream model:** σ⁻¹(E_m) ≈ βᵀS_m + α, i.e. downstream accuracy is a logistic function of a low-dimensional capability vector S_m.
- **Within a model family:** S_m ≈ θ_f log C_m + ν_f.
- **Takeaway:** we expect one dominant factor, and we test this as hypothesis H1 in the [preregistration](preregistration.md).

**Burnell et al. (2023), *Revealing the structure of language model capabilities*** ([arXiv 2306.10062](https://arxiv.org/abs/2306.10062))
- Factor analysis on HELM data recovers three capability factors rather than one.
- **Takeaway:** factor analysis may recover more than one factor.

***Low-rank matrix completion of LLM benchmark scores*** ([arXiv 2606.24020](https://arxiv.org/abs/2606.24020))
- **Data:** a matrix of 84 models × 133 benchmarks, only 23.3% observed.
- **Finding:** the matrix is roughly rank 2. Rank-2 completion on logit-transformed scores predicts held-out scores to within 4.6 points.
- **Takeaway:** logit-transforming bounded scores before linear methods is standard practice. Imputation is feasible, but any imputed value must be labelled.

***Quantifying construct validity in large language model evaluations*** ([arXiv 2602.15532](https://arxiv.org/abs/2602.15532))
- Argues that latent-factor models of benchmark scores mostly measure model scale.
- Separating scale from capability fits better.
- **Takeaway:** release date or size is a confounder for correlations between benchmarks. We therefore add release-date partial correlations as a sensitivity analysis (H2).

## 3. Item response theory and capability indices

**Epoch Capabilities Index, ECI** (paper [arXiv 2512.00193](https://arxiv.org/abs/2512.00193); MIT code [epoch-research/eci-public](https://github.com/epoch-research/eci-public); [docs](https://epoch.ai/data/eci-documentation))
- **Model:** an IRT-style model in which perf = σ(slope_b · (C_m − D_b)). Each model has a capability C_m, and each benchmark has a difficulty D_b and a slope.
- **Fitting:** a Beta likelihood fitted by MCMC in PyMC, giving 90% posterior intervals.
- **Scale:** fixed by two anchors, Claude 3.5 Sonnet = 130 and GPT-5 = 150.
- **Scope:** uses more than 50 benchmarks. Epoch's [hub page](https://epoch.ai/benchmarks) reports that it switched to the Bayesian fit in November 2026.
- **Caveat:** ECI mixes Epoch's own runs with scores reported by model developers and benchmark maintainers ([Interpreting ECI](https://epoch.ai/data-insights/interpreting-eci)).
- **Takeaway:** we do **not** reimplement ECI. We display Epoch's published `eci_scores.csv` as a composite index and use it as an external reference ranking (H4).

**Polo et al. (2024), *tinyBenchmarks*** ([arXiv 2402.14992](https://arxiv.org/abs/2402.14992))
- Uses an IRT model, p_il = 1 / (1 + exp(−α_iᵀθ_l + β_i)).
- About 100 well-chosen examples estimate full-benchmark accuracy with roughly 2% error.

***Fluid Benchmarking*** ([arXiv 2509.11106](https://arxiv.org/abs/2509.11106))
- Adaptive IRT-based item selection matches or beats random sampling on MMLU with 50× fewer items.
- Item-level methods are out of scope for us, since we only see aggregate scores, but they explain why scores on small item sets are noisy.

## 4. Pairwise-preference arenas

**Chiang et al. (2024), *Chatbot Arena*** ([arXiv 2403.04132](https://arxiv.org/abs/2403.04132))
- Uses a Bradley–Terry model, P(m beats m′) = 1 / (1 + e^{ξ_m′ − ξ_m}).
- Fitted by reweighted maximum likelihood, with sandwich or bootstrap confidence intervals.
- **Takeaway:** an Elo rating is not a percentage. It has no ceiling and no chance level. We never apply percent-scale saturation logic to Elo columns, and we keep LMArena's published `rating_lower` and `rating_upper`.

**Singh et al. (2025), *The Leaderboard Illusion*** ([arXiv 2504.20879](https://arxiv.org/abs/2504.20879))
- Meta privately tested 27 model variants before the Llama-4 release.
- The two largest providers each received roughly 19–20% of all battle data.
- **Takeaway:** arena ratings have selection effects. We show them as one source among many, never as ground truth.

## 5. Self-reported versus independent scores and evaluation settings

**Mostly consistent:** Epoch ([Self-reported GPQA](https://epoch.ai/data-insights/self-reported-gpqa)) found that all 8 developer-reported GPQA Diamond scores it checked fell inside Epoch's own confidence intervals (p = 0.32–0.95).

**A counterexample:** OpenAI's o3 scored about 10% on FrontierMath in Epoch's independent test, well below the highest figure OpenAI had shown ([TechCrunch, 2025-04-20](https://techcrunch.com/2025/04/20/openais-o3-ai-model-scores-lower-on-a-benchmark-than-the-company-initially-implied)).

**Evaluation settings move scores** ([Epoch, *Why benchmarking is hard*](https://epoch.ai/gradient-updates/why-benchmarking-is-hard)):
- The scaffold alone shifted SWE-bench Verified scores by up to 11–15 points.
- MiniMax reported a 23-point τ-bench gap between two API providers serving the same model.
- GPQA Diamond ranged from 74% to 80% across prompts and temperatures.

**Takeaway:** every score must carry its settings (who ran it, reasoning effort, scaffold, tools, pass@k, version). Self-reported scores must be labelled, and the analyses use independent scores by default. Whether self-reports run higher is an open empirical question, tested as H3.

## 6. Saturation and contamination

***Benchmark saturation*** ([arXiv 2602.16763](https://arxiv.org/abs/2602.16763))
- About half of the 60 benchmarks studied are saturated.
- Saturation rises with benchmark age.
- Expert curation predicts which benchmarks last; whether the test data is public does not.

**Epoch** notes that benchmarks tend to saturate within 1–3 years ([Interpreting ECI](https://epoch.ai/data-insights/interpreting-eci)).

**Zhang et al. (2024), GSM1k** ([arXiv 2405.00332](https://arxiv.org/abs/2405.00332))
- Some models score up to 8 points lower on a fresh, GSM8K-like test set.
- The gap correlates (r² = 0.36) with how likely the model is to reproduce GSM8K examples, which is evidence of contamination.

**Takeaway:** saturation and quality flags belong on every benchmark page. "Saturated" is computed from data (the frontier is within a margin of the ceiling) or taken from Epoch's `superseded_by` field.

## 7. Construct validity, agreement and leaderboard quality

**Bean et al. (2025), *Measuring what Matters*** ([arXiv 2511.04703](https://arxiv.org/abs/2511.04703))
- A review of 445 LLM benchmarks found that only 16% use uncertainty estimates or statistical tests.
- The authors give 8 recommendations, including stating the construct measured and reporting uncertainty.
- **Takeaway:** show stderr and CIs wherever a source provides them.

**Perlitz et al. (2024), *Benchmark Agreement Testing (BAT)*** ([arXiv 2407.13696](https://arxiv.org/abs/2407.13696))
- Kendall's τ between Arena and MT-Bench ranges from 0.65 to 0.99 depending on which models are included.
- Their recommended practice:
  - compare against an aggregate of reference benchmarks;
  - use at least 10 models;
  - judge agreement with a z-score threshold;
  - report several granularities.
- **Takeaway:** our minimum overlap of 15 models per correlation pair is stricter than BAT's 10.

***Beyond Static Leaderboards: Predictive Validity*** ([arXiv 2606.19704](https://arxiv.org/abs/2606.19704))
- A position paper arguing that aggregate leaderboards fail to predict deployed agent performance.
- The authors acknowledge their evidence is thin.

***LBOps: leaderboard smells*** ([arXiv 2407.04065](https://arxiv.org/abs/2407.04065))
- A study of 1,045 foundation-model leaderboards that identified 8 kinds of "leaderboard smells".
- Examples: unclear provenance and inconsistent settings.

## 8. Benchmark selection

***Submodular Benchmark Selection*** ([arXiv 2605.02209](https://arxiv.org/abs/2605.02209))
- For choosing a small benchmark subset, facility-location and explained-variance objectives beat entropy and mutual-information objectives.
- This matters for choosing the "core set" behind any composite (H4). We use a simpler, preregistered rule: popular, unsaturated benchmarks with high coverage, spanning categories.

## 9. Entity resolution of model names

**No dedicated paper:** we found no paper on matching LLM names across leaderboards **[U]**.

**Practice on existing sites:**
- **modelgrep** matches models across sources by ID only, never by name ([methodology](https://modelgrep.com/methodology)).
- **GitHub's model-alias spec** treats reasoning effort as a parameter (`opus?effort=high`) rather than a separate model ([spec](https://github.github.com/gh-aw/specs/model-alias-specification/)).
- **LLMs Tiger** keeps one row per model and benchmark and prefers official or independent scores over self-reported ones ([methodology](https://llmstiger.com/methodology)).

**Takeaway:** the canonical ID excludes effort, snapshot and scaffold, which are stored as attributes. Fuzzy matching only *suggests* aliases, and every accepted alias is reviewed and committed.

## 10. Implications for this project

| Insight (source) | Design decision |
|---|---|
| Composites over diverse benchmarks are unstable (Zhang & Hardt; Vote'n'Rank) | No composite leaderboard on the site. The report gives rank intervals and leave-one-benchmark-out stability (H4). We display existing composites (ECI, the AA index) labelled as such. |
| Benchmark scores are low-rank (Ruan et al.; arXiv 2606.24020) | Test the general-factor hypothesis (H1). Use logit transforms before PCA. Label any imputation. |
| Settings shift scores by 6–23 points (Epoch) | Store effort, scaffold, tools, pass@k and version with every score. Never merge benchmark versions. Choose headline scores by a published rule. |
| Self-reports can differ (o3/FrontierMath) but often agree (Epoch GPQA) | Label every score with who ran it. Analyses use independent scores by default. Test the self-report gap (H3). |
| Benchmarks saturate within 1–3 years (Epoch; arXiv 2602.16763) | Saturation flag and frontier-over-time chart for each benchmark. |
| Few benchmarks report uncertainty (Bean et al.) | Show stderr and CIs when available. Bootstrap CIs for every analysis statistic. |
| Arena selection effects (Leaderboard Illusion) | Arena ratings are one source among many, shown with their own intervals. |
| Release date confounds correlations (arXiv 2602.15532) | Release-date partial correlations as a sensitivity check (H2). |
| Matching by ID is safer than by name (modelgrep) | Reviewed alias table. No automatic fuzzy merges. Unresolved names reported, not dropped silently. |
