# Progress log

The newest entry is at the top. Each entry answers four questions: what is done, what is in progress, what comes next, and what has gone well or badly so far.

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
