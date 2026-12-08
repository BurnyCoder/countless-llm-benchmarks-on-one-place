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
