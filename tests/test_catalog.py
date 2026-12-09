"""Benchmark catalog: curated YAML + exact (source, raw_benchmark) aliases + auto entries from source registries."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
import yaml

from llmbench.catalog import (
    CATEGORIES,
    alias_index,
    auto_entries,
    build_catalog,
    load_curated,
    seed_catalog,
    source_aliases,
)
from llmbench.schema import BENCHMARK_COLUMNS


def registry(*rows: dict) -> pd.DataFrame:
    """Benchmark registry frame with BENCHMARK_COLUMNS (unspecified columns empty)."""
    return pd.DataFrame([{c: r.get(c) for c in BENCHMARK_COLUMNS} for r in rows], columns=BENCHMARK_COLUMNS)


GPQA = {
    "source_id": "epoch",
    "raw_benchmark": "GPQA diamond",
    "source_slug": "gpqa-diamond",
    "title": "GPQA Diamond",
    "domains": "Science",
}
METR = {
    "source_id": "epoch",
    "raw_benchmark": "METR Time Horizons",
    "source_slug": "metr-time-horizons",
    "title": "METR Time Horizons",
    "domains": "Software engineering|Long context",
}
ECI = {"source_id": "epoch", "raw_benchmark": "Epoch Capabilities Index", "source_slug": "eci", "title": "ECI"}


def write_yaml(path, data):
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_categories_follow_epoch_domain_vocabulary():
    for label in ("Science", "Software engineering", "Long context", "Writing & creativity", "Other"):
        assert label in CATEGORIES.values()
    assert "composite-index" in CATEGORIES


def test_auto_entries_take_primary_domain_and_slug():
    entries = auto_entries(registry(GPQA, METR, ECI), taken=set(), ids=set())
    by_id = {e.id: e for e in entries}
    assert by_id["gpqa-diamond"].category == "science" and by_id["gpqa-diamond"].name == "GPQA Diamond"
    assert by_id["metr-time-horizons"].category == "software-engineering"  # First listed domain = primary.
    assert by_id["eci"].category == "other"  # No domains: never guessed.
    assert all(not e.curated for e in entries)
    assert by_id["gpqa-diamond"].aliases == {"epoch": ["GPQA diamond"]}


def test_curated_entry_wins_and_alias_is_exact(tmp_path):
    p = write_yaml(
        tmp_path / "b.yaml",
        {
            "eci": {
                "name": "Epoch Capabilities Index",
                "category": "composite-index",
                "aliases": {"epoch": ["Epoch Capabilities Index"]},
            }
        },
    )
    cat = build_catalog(load_curated(p), registry(GPQA, ECI))
    idx = alias_index(cat)
    assert idx[("epoch", "Epoch Capabilities Index")] == "eci"
    assert next(e for e in cat if e.id == "eci").curated and next(e for e in cat if e.id == "eci").category == (
        "composite-index"
    )
    assert ("epoch", "gpqa diamond") not in idx  # Case matters: exact aliases only, no normalisation.
    assert len(cat) == 2


def test_auto_id_collision_gets_source_suffix():
    other = GPQA | {"source_id": "lmarena"}
    ids = {e.id for e in auto_entries(registry(GPQA, other), taken=set(), ids=set())}
    assert ids == {"gpqa-diamond", "gpqa-diamond-lmarena"}  # Separate until a human aliases them together.


def test_auto_id_never_reuses_a_taken_fallback(tmp_path):
    taken = {"gpqa-diamond", "gpqa-diamond-epoch"}  # Both the slug and its source-suffixed fallback are curated.
    assert [e.id for e in auto_entries(registry(GPQA), taken=set(), ids=taken)] == ["gpqa-diamond-epoch-2"]
    p = write_yaml(tmp_path / "b.yaml", {i: {"name": i, "category": "science", "aliases": {"x": [i]}} for i in taken})
    assert seed_catalog(p, registry(GPQA)) == ["gpqa-diamond-epoch-2"]
    assert yaml.safe_load(p.read_text(encoding="utf-8"))["gpqa-diamond-epoch"]["aliases"] == {
        "x": ["gpqa-diamond-epoch"]
    }


@pytest.mark.parametrize(
    "data, msg",
    [
        ({"x": {"name": "X", "category": "not-a-category", "aliases": {"epoch": ["X"]}}}, "category"),
        ({"Bad Id": {"name": "X", "category": "science", "aliases": {"epoch": ["X"]}}}, "id"),
        (
            {
                "a": {"name": "A", "category": "science", "aliases": {"epoch": ["X"]}},
                "b": {"name": "B", "category": "science", "aliases": {"epoch": ["X"]}},
            },
            "alias",
        ),
        ({"a": {"name": "A", "category": "science", "aliases": {"epoch": ["X"]}, "typo_field": 1}}, "typo_field"),
    ],
)
def test_invalid_catalog_rejected(tmp_path, data, msg):
    with pytest.raises(ValueError, match=msg):
        load_curated(write_yaml(tmp_path / "b.yaml", data))


def test_committed_catalog_is_valid():
    path = Path(__file__).resolve().parents[1] / "config" / "benchmarks.yaml"
    entries = {e.id: e for e in load_curated(path)}  # Raises on bad category/id/alias or unknown field.
    assert entries["eci"].category == "composite-index"  # Composites must never enter the analyses.
    assert all(e.aliases for e in entries.values())


def test_seed_appends_without_touching_curated(tmp_path):
    p = write_yaml(
        tmp_path / "b.yaml",
        {
            "gpqa-diamond": {
                "name": "GPQA Diamond (curated)",
                "category": "science",
                "aliases": {"epoch": ["GPQA diamond"]},
                "notes": "keep",
            }
        },
    )
    added = seed_catalog(p, registry(GPQA, METR))
    assert added == ["metr-time-horizons"]
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    assert data["gpqa-diamond"]["name"] == "GPQA Diamond (curated)" and data["gpqa-diamond"]["notes"] == "keep"
    assert (
        data["metr-time-horizons"]["category"] == "software-engineering" and "curated" not in data["metr-time-horizons"]
    )
    assert seed_catalog(p, registry(GPQA, METR)) == []  # Idempotent.


def test_seed_keeps_comments(tmp_path):
    p = tmp_path / "b.yaml"
    p.write_text(
        "# header\ngpqa-diamond:\n  name: GPQA Diamond\n  category: science\n"
        "  paper: https://arxiv.org/abs/2311.12022  # Title checked via arXiv API.\n"
        "  aliases:\n    epoch:\n    - GPQA diamond\n",
        encoding="utf-8",
    )
    assert seed_catalog(p, registry(GPQA, METR)) == ["metr-time-horizons"]
    text = p.read_text(encoding="utf-8")
    assert "# Title checked via arXiv API." in text and "# header" in text  # Before: every comment was lost.
    assert load_curated(p)[1].id == "metr-time-horizons"


def test_source_aliases_for_the_fetch_gate(tmp_path):
    p = write_yaml(
        tmp_path / "b.yaml",
        {"gpqa-diamond": {"name": "G", "category": "science", "aliases": {"epoch": ["GPQA diamond"]}}},
    )
    assert source_aliases(p, "epoch") == {"GPQA diamond"} and source_aliases(p, "lmarena") == set()
    assert source_aliases(tmp_path / "missing.yaml", "epoch") == set()
