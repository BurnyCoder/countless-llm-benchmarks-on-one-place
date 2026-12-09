"""Tests for schema validation, score_id stability and typed CSV reading."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from llmbench.fileio import write_csv
from llmbench.schema import ID_FIELDS, SCORE_COLUMNS, read_scores, score_id, validate_scores


def make_row(**over) -> dict:
    row = {c: None for c in SCORE_COLUMNS}
    row.update(
        source_id="t",
        raw_model="m",
        raw_benchmark="b",
        value=50.0,
        unit="percent",
        run_by="third_party",
        fetched_at="2026-12-08T00:00:00Z",
        source_url="https://example.org",
        license="CC-BY-4.0",
        redistribute=True,
        attribution="test",
    )
    row.update(over)
    row["score_id"] = row.get("score_id") or score_id(row)
    return row


def test_valid_frame_has_no_errors():
    assert validate_scores(pd.DataFrame([make_row()])) == []


def test_percent_out_of_range_is_rejected():
    errors = validate_scores(pd.DataFrame([make_row(value=0.5 * 1000)]))
    assert errors and "outside plausible range" in errors[0]


def test_nan_value_rejected():
    assert validate_scores(pd.DataFrame([make_row(value=math.nan)]))


def test_bad_run_by_rejected():
    assert validate_scores(pd.DataFrame([make_row(run_by="vendor")]))


def test_duplicate_ids_rejected():
    r = make_row()
    assert any("duplicate" in e for e in validate_scores(pd.DataFrame([r, r])))


def test_score_id_depends_on_configuration():
    assert score_id(make_row(reasoning_effort="high")) != score_id(make_row(reasoning_effort="low"))
    assert score_id(make_row()) == score_id(make_row())


def test_read_scores_keeps_ids_as_strings(tmp_path):
    rows = [make_row(score_id="1234e5678901", raw_model="0123", benchmark_version="1.10")]
    write_csv(pd.DataFrame(rows), tmp_path / "s.csv")
    back = read_scores(tmp_path / "s.csv")
    assert back.loc[0, "score_id"] == "1234e5678901"  # Would become a float without explicit dtypes.
    assert back.loc[0, "raw_model"] == "0123" and back.loc[0, "benchmark_version"] == "1.10"
    assert back.loc[0, "redistribute"] is True and back.loc[0, "verified"] is None
    assert validate_scores(back) == []


def test_read_scores_fills_columns_added_to_the_schema_later(tmp_path):
    # A last-good file written before `shots` existed must stay readable, or one schema change blocks every refresh.
    df = pd.DataFrame([make_row()]).drop(columns=["shots"])
    write_csv(df, tmp_path / "s.csv")
    back = read_scores(tmp_path / "s.csv")
    assert list(back.columns) == SCORE_COLUMNS and back.loc[0, "shots"] is None and validate_scores(back) == []


def test_read_scores_refuses_a_file_without_core_columns(tmp_path):
    (tmp_path / "s.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not a score file"):
        read_scores(tmp_path / "s.csv")


def test_score_id_unchanged_by_a_new_empty_id_field():
    # Rows without shots keep the id they had before `shots` joined ID_FIELDS; rows with shots get a new one.
    import hashlib

    row = make_row()
    legacy = [str(row.get(f) or "") for f in ID_FIELDS if f != "shots"] + [""]
    assert score_id(row) == hashlib.sha1("\x1f".join(legacy).encode("utf-8")).hexdigest()[:12]
    assert score_id(row | {"shots": "5"}) != score_id(row)
