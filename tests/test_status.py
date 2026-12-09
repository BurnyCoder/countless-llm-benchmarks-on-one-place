"""Tests for the run summary that the refresh workflow writes to the GitHub job summary."""

from __future__ import annotations

import re

from llmbench.status import markdown

STATUS = {
    "epoch": {"name": "Epoch AI", "status": "ok", "rows": 7447, "n_models": 1311, "n_benchmarks": 84,
              "as_of": "2026-12-08", "last_success": "2026-12-09", "error": None, "forced": None},
    "openrouter": {"name": "OpenRouter", "status": "skipped", "rows": 900, "as_of": "2026-12-08",
                   "last_success": "2026-12-08", "error": "missing env: ['OPENROUTER_API_KEY']"},
    "x": {"name": "X", "status": "rejected", "error": "a | b: rows dropped", "forced": None},
}  # fmt: skip


def test_one_row_per_source_with_status_and_counts():
    md = markdown(STATUS, {"n_cells": 5022, "n_models": 541, "n_benchmarks": 84, "n_conflict_cells": 17})
    lines = md.splitlines()
    assert lines[0].startswith("## ") and any(line.startswith("| Source |") for line in lines)
    epoch = next(line for line in lines if line.startswith("| Epoch AI"))
    assert "ok" in epoch and "7,447" in epoch and "2026-12-08" in epoch
    assert "missing env" in next(line for line in lines if line.startswith("| OpenRouter"))
    assert "5,022 headline cells" in md


def test_pipes_in_errors_cannot_break_the_table():
    lines = markdown(STATUS, None).splitlines()
    row = next(line for line in lines if line.startswith("| X"))
    separators = re.compile(r"(?<!\\)\|")  # Cell borders: pipes not escaped with a backslash.
    assert len(separators.findall(row)) == len(separators.findall(lines[2]))  # Same columns as the header.
    assert r"a \| b" in row


def test_no_status_says_so():
    assert "No source has run yet" in markdown({}, None)
