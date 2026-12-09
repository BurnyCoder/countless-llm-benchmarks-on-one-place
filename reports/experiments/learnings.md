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

## From entity resolution, merging and the site (M2, 2026-12-09)

- **Conflict flags are a debugging instrument.** Hypothesis: the 63 conflict cells of the first build were real disagreements between evaluators. Test: open the raw rows behind each flagged cell. Result: mostly falsified. Most flags came from configuration differences the parser had not captured:
  - Aider's edit format;
  - thinking budgets (1K/8K/16K);
  - Epoch's "with fallback" runs;
  - efforts written only in the display label ("(120K, Max)").

  After those fixes, 24 remain. They are either genuinely different numbers for one configuration (GSM8K from different papers, two HELM rows) or upstream model groupings worth reviewing. The lesson: a flag with a precise definition, inspected row by row, finds parser gaps faster than unit tests written in advance.
- **Upstream link fields can mean different things for different rows.** Epoch's `homepage_link` is the benchmark's homepage for creator- and Epoch-run benchmarks, but the score source for "model-developer" entries (ANLI → the Phi-3 report, GSM8K → HELM). Found while checking the catalog page for ANLI. Lesson: before showing a field under a label, check what it holds per row type.
- **Label vocabulary should be mined, not guessed.** Before writing the label-effort parser, every parenthetical in Epoch's display names was counted (227 distinct). The parser was written against that list ("no thinking", "non-reasoning", "adaptive reasoning, max effort", "x-high"). Word boundaries matter: without them "low" matches "follow". A heredoc turned `\b` into a backspace character on the first try, which the tests caught.
- **Hash-seed nondeterminism is testable cheaply.** Running two builds in separate processes with different `PYTHONHASHSEED` values and comparing every output byte (about 20 s) tests "rebuild = no diff" directly, without auditing every set or dict iteration by hand.
- **Keep client bundles free of page data.** Astro bundles whatever a browser script imports. The number formatter lives in a JSON-free module (`site/src/lib/format.ts`); importing it from `data.ts` would have pulled about 3.5 MB of page JSON into the matrix bundle.
- **"Self-reported" was the wrong word.** 625 of the 641 non-independent headline cells of the first build had an *unknown* evaluator; only 16 were developer reports. The site therefore says "not independently run (self-reported or evaluator unknown)", and the field became `not_independent`.
- **Defaults decide labels.** A default of "maintainer" for links with an unrecognised host made 752 headline cells (15%) count as independent without evidence, including scores copied from the Gemini 1.5 report and the PaLM paper. A default needs a source of its own. The registry's per-benchmark `evaluator` field is one; without it the default is "unknown". Separately, a paper host says nothing about who ran a model, because the paper may be the benchmark's own or a developer's report.
- **"Not stated" is not "lowest".** Ranking unstated effort below explicit "none" made reasoning-off runs win over default runs in 49 headline cells. The ordering has to reflect what an unstated setting usually is (the provider default), not just put unknowns last.
- **Library type definitions can lag the runtime.** Tabulator 6.7.1 writes string column titles and string tooltips with `innerHTML`, but accepts DOM nodes. `@types/tabulator-tables` 6.3 still declares string-only tooltip returns. Reading the shipped `tabulator_esm.mjs` settled both questions faster than the docs.
- **An independent reviewer finds what a self-check does not.** The review re-implemented the headline rule and confirmed the mechanics in all 5,022 cells. Every substantive finding was about inputs (run-by defaults, effort parsing) or wording ("self-reported", "everywhere", "closed"), the parts the author's own checks did not test.
- **Re-parse, then rebuild, then commit, every time.** After the review fixes, one last `fetch --offline` (run only to count dropped rows) applied the final label parser to `data/sources/epoch.csv`, but `data/processed` was not rebuilt. CI's new "committed outputs are up to date" step failed on the PR. Rebuilding gave 231 tie-broken cells, not 233. A fresh clone built in Linux matched the Windows build byte for byte, so the failure was a stale commit, not nondeterminism. The step paid for itself on its first run. Also, re-derive every number in the docs from the final data, not from intermediate runs: three counts quoted in commit messages (375, 51, 233) were from intermediate states.

## From the M1 review fixes (2026-12-09)

- **Fail closed beats skip-and-warn when one source feeds the site.** The old parser dropped a broken file and
  published the rest. One renamed column silently deleted a benchmark, and the daily job would have compounded it: a
  gate that compares with yesterday cannot catch a loss that was already accepted once. Raising inside `parse()`
  reuses the existing last-good mechanism instead of adding a new one.
- **A gate keyed on row ids is blind when the ids change.** The value-shift gate matched rows by `score_id`. The fixes
  on this branch re-keyed every Lech Mazur row (its file names the id column `ID`, not `id`) while dividing its values
  by 10, and the gate saw nothing; only DeepResearch Bench was flagged. Replaying the gate on the real before/after
  pair found the gap; a fallback to per-benchmark medians closed it. Lesson: replay every new gate on the change that
  motivated it.
- **Schema evolution needs a reader that accepts the previous file.** Adding `shots` made yesterday's last-good file
  unreadable (`KeyError` in `read_scores`), so the first refresh after the change would have failed, and every later
  one too. Hashing a new ID field only when it is set kept 5,017 of 7,447 score ids stable.
- **Every new regex needs negative examples taken from the data.** `[-_](thinking|reasoning)$` read
  "claude-4.6-opus-no-thinking" as thinking. The tests had only positive cases. Looking at the raw rows behind each of
  the 14 changed effort labels found it within minutes.
- **The "hidden settings" were mostly visible upstream.** The review showed that at least 116 of 231 tie-broken cells
  were 0-shot vs few-shot pairs. Reading the columns Epoch already publishes cut tie-broken cells to 141, and rows that
  collide on every ID field from 760 to 354. The flag was right to exist; the parser was the gap.
- **Check a definition before putting it in a tooltip.** The first ceiling tooltip said Epoch's ceilings sit below 100
  because some items are unsolvable. Epoch's [ECI methodology](https://epoch.ai/publications/eci-bayesian-methodology)
  defines the ceiling as the highest achievable score and caps scores above it, but gives no reason. The sentence was
  removed.

## From the M3 deploy and the M4 sources (2026-12-09)

- **A pushed commit made with `GITHUB_TOKEN` does not start other workflows.** That is why `refresh.yml` calls
  `deploy.yml` through `needs:` and `workflow_call`
  ([GitHub docs](https://docs.github.com/en/actions/security-for-github-actions/security-guides/automatic-token-authentication#using-the-github_token-in-a-workflow)).
  The no-commit check only passed once status dates had day precision: a timestamp made every run a new commit.
- **A listing is not a registry.** OpenRouter `/models` lists slugs without saying which listed slugs are one model.
  Treating each one as its own group duplicated curated models. The resolver now builds curated groups first and
  lets a listing row join one only by exact key. Joining by base key would have merged Ministral 3 3B (2025) into
  Ministral 3B (2024), which the review of the resolution diff showed.
- **An undated alias is a guess in disguise.** OpenRouter's `openai/gpt-4o` points at whichever snapshot OpenRouter
  serves. Indexing it let every source's bare "gpt-4o" resolve to it. The golden case written in M2 ("an undated name
  with three dated releases is never guessed") caught this. Golden tests on the real registry pay off whenever a new
  source lands.
- **Masking volatile fields must not mask bugs.** The fetch comparison ignored the `attribution` column, because
  that column embeds the snapshot date. That also hid a broken citation (a literal `{as_of}`) and would have kept it
  forever. Comparing with the date replaced by a sentinel keeps "same data, new date" quiet and lets template fixes
  through. The first mask used `{as_of}` itself as the sentinel, which made the broken and the fixed strings equal.
- **Offline re-parses read the newest *local* raw folder.** Locally that was a day older than what CI had committed.
  Re-parsing it overwrote `epoch.csv` with older data (one row fewer, as_of a day earlier). Check `git diff --stat
  data/sources` after any offline re-parse; a live fetch, or restoring from `main`, fixes it.
- **A required citation has two layers.** Each OpenRouter row cites its upstream evaluator, "Source: Artificial
  Analysis (artificialanalysis.ai) via OpenRouter (openrouter.ai/rankings)". OpenRouter's `meta.citation` is null on
  unfiltered calls, so the per-source wording comes from its docs. Pages therefore list the citation of each row
  they show, not one line per source. Otherwise a page showing AA indices would only say "OpenRouter".
- **Usage gaps are missing data.** `rankings-daily` lists a top set per day. A model outside it on a given day has
  unknown usage, not zero. The chart breaks the line on those days, and the text says how many of the 30 days are
  known.
- **`:free` is a variant of the same model.** OpenRouter's FAQ defines it as a free version of the model with its
  own rate limits ([FAQ](https://openrouter.ai/docs/faq)). Folding it into the base slug mapped 5 more usage series.

## From the M4 independent review (2026-12-09)

- **"Resolved" is not "correct".** The top-100 check passed while 12 LMArena cells showed one dated release under
  another's model. Two things caused it:
  - new ids dropped the snapshot, so "ERNIE-5.0-Preview (1022)" and "(1203)" got one id;
  - base-key matches ignored dates, so "Qwen-Max (0919)" landed on Qwen2.5-Max, whose only known version is
    2025-01-25.

  A coverage check needs a correctness twin. The new invariant asserts that names on one model, in one source and
  benchmark, never carry contradicting dates.
- **Compare dates as partial dates, not strings.** Sources write one release as "0125", "2025-01-25", "20250125",
  "01-2025" or "Jan 2025". Reading each as (year, month, day) with unknown parts left open makes "fits" decidable:
  every field both state must agree. Tokens that are not dates ("002") must match exactly.
- **A listing date is not a version.** OpenRouter's permaslug `qwen/qwen3.7-max-20260520` says when OpenRouter added
  the model, while LMArena names the vendor snapshot 20260517. Only a listing's display name ("Command R (08-2024)")
  is version evidence.
- **Siblings are per benchmark.** "Claude Opus 4 (Search)" in the search arena and "Claude Opus 4 (20250514)" in the
  text arena are one model in two settings. Comparing all of a source's names for a model, not per benchmark, first
  split such names off wrongly (6 LMArena search-arena entries).
- **Removing an alias is a test of the resolver.** After the fix, resolving each aliased name without its alias
  showed that 4 of 7 aliases were redundant. Fewer hand-made mappings means fewer places for silent errors.
- **Day-to-day ids must not depend on growing counters.** A Design Arena tie-breaker used the tournament count,
  which changes every day.
- **Variants enter top lists independently.** Summing paid and `:free` usage per day turns missing data into drops.
  Keep one series per variant and call the window total a lower bound.
- **Pin downloads to the revision you record.** Recording the HF dataset's sha and then downloading from `main`
  can pair metadata of one commit with files of the next.

