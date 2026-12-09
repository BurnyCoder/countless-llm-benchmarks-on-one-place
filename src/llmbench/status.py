"""Run summary in Markdown: one table row per source plus the build's headline counts.

Global context:
    The daily refresh workflow (.github/workflows/refresh.yml) appends this to the GitHub job summary, so a
    maintainer sees at a glance which sources refreshed, which were skipped, rejected or failed, and why,
    without opening logs. Input is data/status/sources.json (written by fetch.py) and
    data/processed/summary.json (written by `llmbench build`).
    Job summaries: https://docs.github.com/en/actions/using-workflows/workflow-commands-for-github-actions#adding-a-job-summary

Local explanation:
    `markdown()` is pure (dicts in, text out) so it is tested without files. Table cells escape `|`, the
    only character that would split a GitHub-flavoured Markdown table cell, and newlines.
    GFM tables: https://github.github.com/gfm/#tables-extension-
"""

from __future__ import annotations

COLUMNS = ["Source", "Status", "Rows", "Models", "Benchmarks", "Data as of", "Last success", "Note"]
COUNTS = [  # summary.json key -> label, in display order.
    ("n_cells", "headline cells"),
    ("n_models", "models"),
    ("n_benchmarks", "benchmarks"),
    ("n_not_independent_cells", "not independently run"),
    ("n_conflict_cells", "conflicts"),
    ("n_tie_broken_cells", "tie-broken"),
    ("n_unresolved_names", "unresolved names"),
]


def _cell(value: object) -> str:
    """One table cell: thousands separators for ints, '-' for missing, pipes and newlines escaped."""
    if value is None or value == "":
        return "-"
    text = f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else str(value)
    return text.replace("|", "\\|").replace("\n", " ")


def markdown(status: dict[str, dict], summary: dict | None) -> str:
    """Markdown for the job summary: a heading, the per-source table and the build counts."""
    lines = ["## Data refresh", ""]
    if not status:
        return "\n".join([*lines, "No source has run yet (data/status/sources.json is empty).", ""])
    lines += ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    for sid, st in sorted(status.items()):
        note = st.get("error") or ("forced: comparison gates skipped" if st.get("forced") else "")
        row = [st.get("name") or sid, st.get("status"), st.get("rows"), st.get("n_models"), st.get("n_benchmarks")]
        row += [st.get("as_of"), st.get("last_success"), note[:300]]
        lines.append("| " + " | ".join(_cell(v) for v in row) + " |")
    if summary:
        counts = ", ".join(f"{summary[k]:,} {label}" for k, label in COUNTS if isinstance(summary.get(k), int))
        lines += ["", f"**Build:** {counts}."]
    return "\n".join([*lines, ""])
