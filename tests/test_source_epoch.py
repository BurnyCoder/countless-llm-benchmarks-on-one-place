"""Fixture tests for the Epoch AI adapter (tests/fixtures/epoch/benchmark_data.zip = trimmed real download)."""

from __future__ import annotations

import shutil
import zipfile

import pytest

from llmbench.schema import MODEL_COLUMNS, validate_scores
from llmbench.sources import epoch
from llmbench.sources.epoch import EpochAdapter
from tests.conftest import FIXTURES

FIX = FIXTURES / "epoch"


@pytest.fixture(scope="module")
def df():
    return EpochAdapter().parse(FIX)


@pytest.fixture(scope="module")
def bench():
    return EpochAdapter().benchmarks(FIX).set_index("raw_benchmark")


def test_benchmark_registry_covers_every_scored_benchmark(df, bench):
    assert set(df.raw_benchmark) <= set(bench.index)  # Each score row can be joined to catalog metadata.
    assert bench.index.is_unique


def test_benchmark_registry_join_by_name_and_by_file_stem(bench):
    g = bench.loc["GPQA diamond"]  # Epoch-run file: registry id == benchmark name.
    assert (g.source_slug, g.title, g.domains, g.chance, g.ceiling) == (
        "gpqa-diamond",
        "GPQA Diamond",
        "Science",
        25,
        97,
    )
    assert g.paper == "https://arxiv.org/abs/2311.12022" and g.unit == "percent" and g.higher_is_better
    assert g.page_url == "https://epoch.ai/benchmarks/gpqa-diamond" and g.short_description.startswith("A challenging")
    w = bench.loc["WebDev Arena"]  # External file: registry id == file stem; Epoch renamed the display title.
    assert (w.source_slug, w.title, w.unit) == ("webdev-arena", "Text Arena (Coding)", "elo")
    assert w.chance is None and w.ceiling is None  # Fraction-based chance/ceiling are meaningless for Elo.
    m = bench.loc["METR Time Horizons"]
    assert m.domains == "Software engineering|Long context" and m.unit == "minutes"
    assert bench.loc["Epoch Capabilities Index"].source_slug == "eci"


def test_benchmark_registry_without_json(tmp_path):
    shutil.copy(FIX / "benchmark_data.zip", tmp_path / "benchmark_data.zip")  # Older raw dirs: zip only.
    b = EpochAdapter().benchmarks(tmp_path).set_index("raw_benchmark")
    assert b.loc["GPQA diamond"].title == "GPQA diamond" and b.loc["GPQA diamond"].short_description is None


def pick(df, benchmark, model, **extra):
    sel = df[(df.raw_benchmark == benchmark) & (df.raw_model == model)]
    for k, v in extra.items():
        sel = sel[sel[k] == v]
    assert len(sel) == 1, sel
    return sel.iloc[0]


def test_schema_valid(df):
    assert validate_scores(df) == []


def test_epoch_run_fraction_becomes_percent_with_stderr(df):
    r = pick(df, "GPQA diamond", "glm-5.4_max")
    assert r.value == pytest.approx(90.53030303, abs=1e-6)  # 0.9053030303 x 100 (value in the real CSV).
    assert r.stderr == pytest.approx(1.756678120, abs=1e-6)
    assert (r.run_by, r.evaluator, r.reasoning_effort, r.redistribute) == ("third_party", "Epoch AI", "max", True)
    assert r.source_url.startswith("https://logs.epoch.ai/")  # Links to the eval log.


def test_scale_0_01_and_override_scale(df):
    assert pick(df, "Aider polyglot", "Qwen3-235B-A22B").value == pytest.approx(59.6)  # Percent stored as 59.6.
    assert pick(df, "LiveBench", "claude-3-7-sonnet-20250219").value == pytest.approx(76.1)  # Override scale 0.01.


def test_elo_and_minutes_units(df):
    w = pick(df, "WebDev Arena", "claude-opus-5-5_max")
    assert (w.unit, w.value, w.ci_low, w.ci_high) == ("elo", 1820.31, 1803.38, 1837.24)
    m = pick(df, "METR Time Horizons", "gemini-3.1-pro-preview")
    assert m.unit == "minutes" and m.value == pytest.approx(384.147435)


def test_scaffold_and_upstream(df):
    t = pick(df, "Terminal Bench", "gpt-5.5_unknown", scaffold="Codex CLI")
    assert t.upstream_source == "tbench.ai" and t.run_by == "maintainer" and t.redistribute is False


def test_linkless_row_inherits_single_file_host(df):
    # The fixture's gpt-oss row has no Source link, but every linked row of the file cites aider.chat,
    # so the mirror-dedup key must be the same host (not the file stem); licence stays conservative.
    g = pick(df, "Aider polyglot", "gpt-oss-120b_high")
    assert g.upstream_source == "aider.chat" and g.redistribute is False


def test_external_permissive_vs_restricted(df):
    assert pick(df, "WebDev Arena", "gpt-6-astra_max").redistribute is True  # arena.ai: CC BY 4.0.
    assert pick(df, "HLE", "claude-fable-5-1_xhigh").redistribute is False  # Upstream terms unknown.


def test_eci_rows(df):
    e = pick(df, "Epoch Capabilities Index", "Claude Fable 5.2")
    assert e.unit == "score" and e.raw_model_group == "Claude Fable 5.2" and e.ci_low < e.value < e.ci_high


def test_skipped_and_unmapped_files(df, tmp_path, caplog):
    assert "ForecastBench" not in set(df.raw_benchmark)  # Explicitly skipped (semantics unverified).
    shutil.copy(FIX / "benchmark_data.zip", tmp_path / "benchmark_data.zip")
    with zipfile.ZipFile(tmp_path / "benchmark_data.zip", "a") as z:
        z.writestr("brand_new_external.csv", "Model version,Score\nx,0.5\n")
    out = EpochAdapter().parse(tmp_path)
    assert len(out) == len(df)  # Unknown file is not guessed...
    assert "unmapped" in caplog.text and "brand_new_external.csv" in caplog.text  # ...but loudly reported.


def test_attribution_has_snapshot_date(df):
    r = pick(df, "GPQA diamond", "flint")
    assert "{as_of}" not in r.attribution and r.source_as_of in r.attribution


def test_registry_rows():
    reg = EpochAdapter().registry(FIX)
    assert list(reg.columns) == MODEL_COLUMNS and (reg["source_id"] == "epoch").all()
    assert (reg["raw_model"] != "").all()


def test_variant_suffix_becomes_scaffold():
    from llmbench.sources.epoch import _variant

    assert _variant("claude-fable-5-fallback_max") == "with fallback"
    assert _variant("claude-fable-5_max") is None


def test_developer_reported_homepage_link_is_not_a_homepage(tmp_path):
    import json

    shutil.copy(FIX / "benchmark_data.zip", tmp_path / "benchmark_data.zip")
    reg = json.loads((FIX / "benchmarks.json").read_text(encoding="utf-8"))
    entry = next(e for e in reg.values() if e.get("homepage_link"))
    entry["evaluator"] = "model-developer"  # Epoch: the link then names where the scores came from.
    (tmp_path / "benchmarks.json").write_text(json.dumps(reg), encoding="utf-8")
    b = EpochAdapter({}).benchmarks(tmp_path).set_index("source_slug")
    assert b.loc[entry["slug"], "homepage"] is None


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ({"evaluator": "benchmark-creator", "homepage_link": "https://arcprize.org/"}, "maintainer"),
        (
            {"evaluator": "benchmark-creator", "homepage_link": "https://artificialanalysis.ai/evaluations/scicode"},
            "third_party",
        ),  # SciCode: the leaderboard Epoch mirrors is run by Artificial Analysis.
        ({"evaluator": None, "homepage_link": "https://artificialanalysis.ai/evaluations/critpt"}, "third_party"),
        ({"evaluator": "model-developer", "homepage_link": None}, "unknown"),  # Numbers compiled from papers.
        ({"evaluator": "epoch-ai"}, "third_party"),
        ({}, "unknown"),  # No registry entry: never assume a maintainer ran it.
    ],
)
def test_default_run_by_comes_from_registry_evaluator(entry, expected):
    assert epoch._default_run_by(entry) == expected
