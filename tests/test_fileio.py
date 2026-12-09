"""Tests for fileio.py: deterministic CSV/JSON output and atomic writes."""

from __future__ import annotations

import math

import pandas as pd
import pytest

from llmbench.fileio import read_json, write_csv, write_json


def test_write_csv_is_sorted_lf_and_byte_stable(tmp_path):
    df = pd.DataFrame({"b": ["y", "x"], "v": [1.0 / 3.0, 2.0]})
    p1, p2 = tmp_path / "a.csv", tmp_path / "b.csv"
    write_csv(df, p1, sort_by=["b"])
    write_csv(df.iloc[::-1], p2, sort_by=["b"])  # Different input order => identical output.
    raw = p1.read_bytes()
    assert raw == p2.read_bytes()
    assert b"\r\n" not in raw  # LF only, even on Windows.
    assert raw.splitlines()[1].startswith(b"x,")  # Sorted by column b.
    assert b"0.3333333333" in raw  # %.10g float format.


def test_csv_roundtrip_keeps_missing_as_nan(tmp_path):
    df = pd.DataFrame({"m": ["a", "b"], "v": [1.5, math.nan]})
    write_csv(df, tmp_path / "x.csv")
    back = pd.read_csv(tmp_path / "x.csv")  # Readers: schema.read_scores and catalog.load_registries.
    assert math.isnan(back.loc[1, "v"])  # Missing stays missing, never 0.


def test_write_json_rejects_nan(tmp_path):
    with pytest.raises(ValueError):
        write_json({"v": math.nan}, tmp_path / "x.json")  # NaN must be converted to null upstream.
    assert not (tmp_path / "x.json").exists()  # Atomic: no partial file left behind.
    assert not list(tmp_path.glob(".*.tmp"))  # No temp file left behind.


def test_write_json_sorted_and_roundtrip(tmp_path):
    write_json({"b": 1, "a": [1, 2]}, tmp_path / "x.json", compact=True)
    assert (tmp_path / "x.json").read_text(encoding="utf-8") == '{"a":[1,2],"b":1}\n'
    assert read_json(tmp_path / "x.json") == {"a": [1, 2], "b": 1}
