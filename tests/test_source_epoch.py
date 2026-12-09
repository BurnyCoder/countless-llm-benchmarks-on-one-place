"""Fixture tests for the Epoch AI adapter (tests/fixtures/epoch/benchmark_data.zip = trimmed real download)."""

from __future__ import annotations

import io
import json
import shutil
import zipfile

import pandas as pd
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


def test_registry_json_is_required(tmp_path):
    # Without benchmarks.json every mirrored row would silently become run_by "unknown" (M1 review, finding 3).
    shutil.copy(FIX / "benchmark_data.zip", tmp_path / "benchmark_data.zip")
    with pytest.raises(FileNotFoundError):
        EpochAdapter().parse(tmp_path)
    with pytest.raises(FileNotFoundError):
        EpochAdapter().benchmarks(tmp_path)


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
    shutil.copy(FIX / "benchmarks.json", tmp_path / "benchmarks.json")
    adapter = EpochAdapter()
    out = adapter.parse(tmp_path)
    assert len(out) == len(df)  # Unknown file is not guessed...
    assert "unmapped" in caplog.text and "brand_new_external.csv" in caplog.text  # ...but loudly reported...
    assert "brand_new_external.csv" in adapter.notes["unmapped"]  # ...and recorded for the status file.
    assert "forecastbench_external.csv" in adapter.notes["skipped"]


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


# ---------------------------------------------------------------- M1 review (2026-12-09) regression tests


def variant(dest, edit=None, add=None, registry=None):
    """Copy the fixture raw dir to dest with zip members edited ({name: fn(DataFrame) -> DataFrame}) or added.

    Member timestamps are kept, so the snapshot date (`source_as_of`) is unchanged.
    """
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(FIX / "benchmark_data.zip") as zin, zipfile.ZipFile(dest / "benchmark_data.zip", "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if edit and info.filename in edit:
                frame = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False)
                data = edit[info.filename](frame).to_csv(index=False, lineterminator="\n").encode("utf-8")
            zout.writestr(info, data)
        for name, text in (add or {}).items():
            zout.writestr(name, text)
    reg = json.loads((FIX / "benchmarks.json").read_text(encoding="utf-8"))
    (dest / "benchmarks.json").write_text(json.dumps(registry(reg) if registry else reg), encoding="utf-8")
    return dest


def scaled(col, factor):
    """Edit function multiplying a numeric column by factor (simulates an upstream unit change)."""

    def edit(d):
        d[col] = (pd.to_numeric(d[col]) * factor).astype(str)
        return d

    return edit


def test_missing_score_column_fails_the_source(tmp_path):
    # Before: GPQA vanished with status ok and no log line at all.
    raw = variant(tmp_path, edit={"gpqa_diamond.csv": lambda d: d.rename(columns={"Best score (across scorers)": "x"})})
    with pytest.raises(ValueError, match=r"gpqa_diamond.csv.*score column"):
        EpochAdapter().parse(raw)


def test_missing_model_version_column_fails_the_source(tmp_path):
    raw = variant(tmp_path, edit={"mmlu_external.csv": lambda d: d.rename(columns={"Model version": "Model"})})
    with pytest.raises(ValueError, match=r"mmlu_external.csv.*Model version"):
        EpochAdapter().parse(raw)


def test_percent_values_out_of_range_fail_the_source(tmp_path):
    raw = variant(tmp_path, edit={"hle_external.csv": scaled("Accuracy", 100)})  # Stored as 0-100, scale 1.0.
    with pytest.raises(ValueError, match=r"hle_external.csv.*outside"):
        EpochAdapter().parse(raw)


def test_fractions_in_a_0_100_file_fail_the_source(tmp_path):
    # LiveBench is pinned to scale 0.01; values that arrive as fractions would otherwise pass as 0.2-0.8 percent.
    raw = variant(tmp_path, edit={"live_bench_external.csv": scaled("Global average", 0.01)})
    with pytest.raises(ValueError, match=r"live_bench_external.csv.*fractions"):
        EpochAdapter().parse(raw)


def test_registry_id_scheme_change_fails_closed(tmp_path):
    raw = variant(tmp_path, registry=lambda r: {k: v | {"id": "x-" + v["id"]} for k, v in r.items()})
    with pytest.raises(ValueError, match=r"registry join"):
        EpochAdapter().parse(raw)


def test_file_without_registry_entry_is_not_ingested(tmp_path):
    raw = variant(tmp_path, registry=lambda r: {k: v for k, v in r.items() if v["id"] != "hle"})
    adapter = EpochAdapter()
    out = adapter.parse(raw)
    assert "HLE" not in set(out.raw_benchmark) and "hle_external.csv" in adapter.notes["unmapped"]


def test_new_metadata_file_flagged_non_percentage_is_not_ingested(tmp_path):
    def add_meta(d):
        row = {c: "" for c in d.columns} | {
            "benchmark": "Elo Bench",
            "source_file": "elo_bench_external.csv",
            "score_column": "Rating",
            "scale": "0.0005",
        }
        return pd.concat([d, pd.DataFrame([row])], ignore_index=True)

    raw = variant(
        tmp_path,
        edit={"benchmark_metadata.csv": add_meta},
        add={"elo_bench_external.csv": "Model version,Rating\nm1,1500\nm2,1200\n"},
        registry=lambda r: r | {"elo": {"id": "elo_bench", "slug": "elo-bench", "non_percentage_score": True}},
    )
    adapter = EpochAdapter()
    out = adapter.parse(raw)  # Before: accepted as 75% and 60%.
    assert "Elo Bench" not in set(out.raw_benchmark) and "elo_bench_external.csv" in adapter.notes["unmapped"]


def test_epoch_non_percentage_benchmarks_keep_their_own_scale(df, bench):
    lm = pick(df, "LMCA", "claude-opus-5_max")  # Pearson correlation x 100, with a +-95% CI half-width.
    assert (lm.unit, lm.value) == ("score", pytest.approx(63.3))
    assert (lm.ci_low, lm.ci_high) == (pytest.approx(60.225), pytest.approx(66.375))
    assert (
        pick(df, "Lech Mazur Writing", "o3-2025-04-16_medium").unit,
        pick(df, "Lech Mazur Writing", "o3-2025-04-16_medium").value,
    ) == ("score", pytest.approx(8.39))  # 0-10 grade.
    drb = pick(df, "DeepResearch Bench", "claude-opus-4-6_high")
    assert (drb.unit, drb.value) == ("score", pytest.approx(0.553))  # Epoch: "falls between 0 and 1".
    assert bench.loc["LMCA"].unit == "score" and bench.loc["LMCA"].chance is None and bench.loc["LMCA"].ceiling is None


CONFIG_CSV = (
    "Model version,Accuracy,Name,Shots,Tools,Tool setting,Reasoning,Autonudge,Scaffold,Date of evaluation,"
    "Last updated,Pass@1 Standard Error,95% CI half-width,Accuracy Standard Error,id\n"
    "m-a,0.5,,0-shot,,,,,,2025-01-02,,,,,r1\n"
    "m-a,0.6,,5,,,,,,,,,,,r2\n"
    "m-b,0.4,,,Search,,,,,,2026-01-05,,,,r3\n"
    "m-b,0.3,,,None,,,,,,,,,,r4\n"
    "m-c,0.2,,,,batch tool,enabled,True,OpenHands,,,4.5,,,r5\n"
    "m-d,0.7,claude-x-20251101-thinking,,,,,,,,,,0.02,0.0002,r6\n"
    "m-e_max,0.7,M E (High),,,,,,,,,,,,r7\n"
)


@pytest.fixture(scope="module")
def cfg(tmp_path_factory):
    raw = variant(tmp_path_factory.mktemp("cfg"), add={})
    with zipfile.ZipFile(raw / "benchmark_data.zip") as z:
        members = {i.filename: (i, z.read(i.filename)) for i in z.infolist()}
    with zipfile.ZipFile(raw / "benchmark_data.zip", "w") as z:
        for name, (info, data) in members.items():
            z.writestr(info, CONFIG_CSV.encode("utf-8") if name == "hle_external.csv" else data)
    out = EpochAdapter().parse(raw)
    return out[out.raw_benchmark == "HLE"].set_index("extra").sort_index()


def row(cfg, rid):
    return next(r for extra, r in cfg.iterrows() if f'"epoch_id": "{rid}"' in extra)


def test_shots_are_read_and_normalised(cfg):
    assert (row(cfg, "r1").shots, row(cfg, "r2").shots) == ("0", "5")
    assert row(cfg, "r1").score_id != row(cfg, "r2").score_id


def test_tools_reasoning_and_scaffold_columns(cfg):
    assert (row(cfg, "r3").tools, row(cfg, "r4").tools) == ("search", "none")
    c = row(cfg, "r5")
    assert (c.tools, c.reasoning_effort, c.scaffold) == ("batched tool", "thinking", "OpenHands + AutoNudge")


def test_thinking_suffix_in_label(cfg):
    assert row(cfg, "r6").reasoning_effort == "thinking"  # HLE: "claude-opus-4-5-20251101-thinking".


def test_eval_date_columns_and_last_updated(cfg):
    assert row(cfg, "r1").eval_date == "2025-01-02"
    r3 = row(cfg, "r3")  # "Last updated" is a leaderboard snapshot date, not an evaluation date.
    assert pd.isna(r3.eval_date) and '"leaderboard_updated": "2026-01-05"' in r3.name  # The frame is indexed by extra.


def test_uncertainty_columns_and_units(cfg):
    assert row(cfg, "r5").stderr == pytest.approx(4.5)  # "Pass@1 Standard Error" is already in percent points.
    d = row(cfg, "r6")  # CI half-width in the score's own unit (fraction) -> x100; SE 0.02 pp is implausible.
    assert (d.ci_low, d.ci_high) == (pytest.approx(68.0), pytest.approx(72.0)) and pd.isna(d.stderr)


def test_real_layouts_for_uncertainty_and_tools(df):
    s = pick(df, "DeepSWE", "gpt-5.6-sol_max")
    assert s.ci_low == pytest.approx(72.6666667 - 2.8298222, abs=1e-6) and s.scaffold == "mini-swe-agent"
    assert pick(df, "APEX-Agents", "gemini-4-carbon_unknown").stderr == pytest.approx(4.3)
    assert pick(df, "OSWorld 2.0", "claude-opus-5_max").tools == "batched tool"


def test_effort_disagreement_is_logged(tmp_path, caplog):
    raw = variant(
        tmp_path,
        edit={"hle_external.csv": lambda d: pd.read_csv(io.StringIO(CONFIG_CSV), dtype=str, keep_default_na=False)},
    )
    EpochAdapter().parse(raw)
    assert "hle_external.csv" in caplog.text and "disagree" in caplog.text  # m-e_max labelled "(High)".


def test_linkless_external_row_falls_back_to_registry_homepage(df):
    assert pick(df, "HLE", "gpt-6-astra_unknown").source_url == "https://scale.com/leaderboard/humanitys_last_exam"


def test_content_key_ignores_added_empty_columns(tmp_path):
    no_id = lambda d: d.drop(columns=["id"])  # noqa: E731
    a = EpochAdapter().parse(variant(tmp_path / "a", edit={"hle_external.csv": no_id}))
    b = EpochAdapter().parse(variant(tmp_path / "b", edit={"hle_external.csv": lambda d: no_id(d).assign(New="")}))
    assert sorted(a.score_id) == sorted(b.score_id)


def test_identical_keys_without_id_get_distinct_ids(tmp_path):
    twice = lambda d: pd.concat([d.drop(columns=["id"]).head(1)] * 2, ignore_index=True).assign(Accuracy=["0.5", "0.6"])  # noqa: E731
    out = EpochAdapter().parse(variant(tmp_path, edit={"hle_external.csv": twice}))
    assert out[out.raw_benchmark == "HLE"].score_id.nunique() == 2


def test_colliding_keys_keep_their_ids_when_upstream_reorders_rows(tmp_path):
    # PR #3 review: a #n suffix in file order would swap which value each score_id names when rows are reordered.
    def twice(d, values):
        return pd.concat([d.drop(columns=["id"]).head(1)] * 2, ignore_index=True).assign(Accuracy=values)

    ids = {}
    for name, values in (("fwd", ["0.5", "0.6"]), ("rev", ["0.6", "0.5"])):
        edit = {"hle_external.csv": lambda d, v=values: twice(d, v)}
        out = EpochAdapter().parse(variant(tmp_path / name, edit=edit))
        hle = out[out.raw_benchmark == "HLE"]
        ids[name] = dict(zip(hle.value.round(6), hle.score_id, strict=True))
    assert ids["fwd"] == ids["rev"] and len(ids["fwd"]) == 2


def test_model_metadata_keys_are_stripped(tmp_path, caplog):
    def spaced(d):
        d.loc[d.model_version == "glm-5.4_max", "model_version"] = "glm-5.4_max "
        return pd.concat([d, d.tail(1)], ignore_index=True)  # Also a duplicate key.

    raw = variant(tmp_path, edit={"model_metadata.csv": spaced})
    out = EpochAdapter().parse(raw)
    assert pick(out, "GPQA diamond", "glm-5.4_max").raw_model_group == "GLM-5.4"
    assert "duplicate" in caplog.text
    assert "glm-5.4_max" in set(EpochAdapter().registry(raw).raw_model)


def test_oversized_zip_member_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(epoch, "MAX_MEMBER_BYTES", 100)
    with pytest.raises(ValueError, match=r"too large"):
        EpochAdapter().parse(variant(tmp_path))
