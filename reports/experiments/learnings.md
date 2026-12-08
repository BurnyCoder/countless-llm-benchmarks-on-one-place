# Learnings

A running log of what we learned (from the literature, from errors, from data) and why each decision was made. Each experiment folder has its own `learnings.md`; this file collects them.

## From the literature and state-of-the-art review (2026-12-08)

- **Settings dominate small differences.**
  - Epoch found that the scaffold alone moves SWE-bench Verified by up to 11–15 points, and that API providers differ by up to 23 points on τ-bench ([source](https://epoch.ai/gradient-updates/why-benchmarking-is-hard)).
  - Decision: every score row stores who ran it and its effort, scaffold, tools, pass@k and benchmark version. We never average raw scores across benchmarks or settings.
- **Composites are fragile.**
  - Zhang & Hardt ([2405.01719](https://arxiv.org/abs/2405.01719)) show that diversity and ranking stability trade off.
  - Decision: no composite leaderboard on the site. Composite stability is a preregistered hypothesis (H4).
- **Licensing shapes the architecture.**
  - Artificial Analysis's free API forbids redistribution ([data-api](https://artificialanalysis.ai/data-api)).
  - The terms of ARC Prize and Scale forbid automated collection.
  - SWE-bench data is CC BY-NC.
  - Decision: each adapter carries a `redistribute` flag and a license. The site's `/sources` page, the HF dataset filter and `docs/licensing.md` are all generated from those flags.
- **Lab adoption is the best signal of what is currently used.**
  - MMLU has 10.9k citations and 932k monthly HF downloads, yet frontier labs no longer report it. Terminal-Bench has about 856 citations and no HF dataset, yet almost every lab reports it.
  - Decision: lab adoption (S1) gets the highest popularity weight (0.35).

## From building (2026-12-08)

- **Duplicate keys in `.env`.** The local `.env` defines `OPENROUTER_API_KEY` twice, and the second copy is a dead key (HTTP 401). python-dotenv keeps the *last* occurrence. `settings.load_secrets` now warns about duplicated keys without printing their values.
- **Module name shadowing.** A module named `io.py` inside the package could shadow the standard library if `src/llmbench` were ever on `sys.path`, so it was renamed to `fileio.py`.

## From the Epoch adapter (M1, 2026-12-08)

- **Rows without an upstream id.** Epoch's Airtable exports leave `id` empty for some rows (Agent Company, SciCode, OSWorld 2.0). Hashing the identity fields alone gave 9 duplicate `score_id`s, and the gate rejected the whole source. Fix: when `id` is empty, the row key falls back to a SHA-1 of the full raw record, and exact duplicates are dropped with a warning. The gate did its job here: it stopped a corrupt file from replacing last-good.
- **Comparing floats across a round trip.** Comparing a fresh parse with the last-good CSV failed whenever float formatting differed. Fix: compare the serialised CSV text, using the same `%.10g` writer and ignoring `fetched_at`. Hex score ids such as `1234e5678901` also have to be read as strings, or pandas parses them as floats.
- **`score_ceiling` is not the best observed score.** Hypothesis: Epoch's `score_ceiling` was the frontier score, because GPQA's 0.97 matches the page's "Highest score: 97%". Test: compare it with the observed maximum for each benchmark. Result: falsified, with only 5 of 78 within 0.5 pp. In 73 of 78 it is 1.0, e.g. SWE-bench Verified has a ceiling of 1.0 and a best of 83.5%. It is an attainable-maximum field, stored as a fraction *after* `scale` (Aider: scale 0.01, ceiling 1.0, best 88%). We take ceiling_pct = score_ceiling × 100 and do not interpret why a handful of ceilings sit below 1 (GPQA 0.97, LMCA 0.85, WeirdML v3 0.90, FrontierMath).
- **Spot-checks catch provenance bugs, not only value bugs.** Every value matched (20/20 on GPQA; 4/4 Aider values against aider.chat itself). The check still exposed inconsistent `upstream_source` keys within one mirror file, which would have split mirror deduplication. Lesson: when spot-checking, look at every column used downstream, not just `value`.
- **Benchmark metadata already exists upstream.** Epoch's site loads a machine-readable registry, `https://epoch.ai/data/benchmarks.json` (107 entries: titles, short descriptions, links, domains). Joining it by file stem replaced a plan to hand-write about 85 descriptions, which would have been error-prone and would go stale. It also surfaced a rename: Epoch's `webdev_arena` file is now titled "Text Arena (Coding)".
- **Categories from an external rule.** Epoch's 13 `domains` became the category taxonomy, with the first-listed domain as primary. This replaced the invented "13 categories" placeholder in the plan and removed researcher freedom ahead of H2 (preregistration Amendment 1).
