"""Fixture tests for the OpenRouter Data API adapter (tests/fixtures/openrouter: trimmed real responses, 2026-12-09)."""

from __future__ import annotations

import copy
import json
import shutil

import pytest

from llmbench.schema import MODEL_COLUMNS, validate_scores
from llmbench.sources.openrouter import OpenRouterAdapter, citation
from tests.conftest import FIXTURES

FIX = FIXTURES / "openrouter"
AS_OF = "2026-12-09"  # meta.as_of of the fixture's benchmarks response, cut to the day.


@pytest.fixture(scope="module")
def df():
    return OpenRouterAdapter().parse(FIX)


def items():
    return json.loads((FIX / "benchmarks.json").read_text(encoding="utf-8"))["data"]


def test_rows_validate_and_need_the_key():
    assert OpenRouterAdapter.requires_env == ("OPENROUTER_API_KEY",)  # Missing key => skipped, last-good kept.
    assert validate_scores(OpenRouterAdapter().parse(FIX)) == []


def test_every_row_carries_its_upstream_citation_with_the_date(df):
    # Docs: each item is attributed by its `source`; AA and Design Arena are credited by name.
    aa = df[df.raw_benchmark.str.startswith("artificial-analysis/")]
    assert set(aa.attribution) == {citation("artificial-analysis", AS_OF)}
    assert "Artificial Analysis (artificialanalysis.ai)" in aa.attribution.iloc[0] and AS_OF in aa.attribution.iloc[0]
    da = df[df.raw_benchmark.str.startswith("design-arena/")]
    assert set(da.attribution) == {citation("design-arena", AS_OF)}
    assert set(df.source_as_of) == {AS_OF}


def test_aa_indices_are_scores_from_the_payload(df):
    src = next(it for it in items() if it["source"] == "artificial-analysis" and it["intelligence_index"] is not None)
    r = df[(df.raw_model == src["model_permaslug"]) & (df.raw_benchmark == "artificial-analysis/intelligence_index")]
    assert len(r) == 1 and r.iloc[0].value == src["intelligence_index"] and r.iloc[0].unit == "score"
    assert r.iloc[0].run_by == "third_party" and r.iloc[0].evaluator == "Artificial Analysis"
    assert not df.raw_benchmark.str.contains("coding_index|agentic_index").any()  # Retired upstream.


def test_openrouter_evals_are_percent_and_search_records_the_tool(df):
    gpqa = df[df.raw_benchmark == "openrouter/gpqa_diamond"]
    src = next(it for it in items() if it.get("benchmark_type") == "gpqa_diamond")
    r = gpqa[gpqa.raw_model == src["model_permaslug"]].iloc[0]
    assert r.value == pytest.approx(src["accuracy"] * 100) and r.unit == "percent" and r.reasoning_effort == "unknown"
    search = df[df.raw_benchmark == "openrouter/search_browsecomp"].iloc[0]
    assert search.tools.startswith("web search: ") and 0 < search.value <= 100


def test_design_arena_keeps_each_upstream_configuration(df):
    muse = df[(df.raw_model == "meta/muse-spark-1.3-20260902") & (df.raw_benchmark == "design-arena/models/website")]
    assert len(muse) == 2  # "Muse Spark 1.3 (xhigh)" and "Muse Spark 1.3 Max" map to one slug.
    assert set(muse.reasoning_effort.fillna("")) == {"xhigh", ""}
    assert set(muse.run_by) == {"maintainer"} and set(muse.unit) == {"elo"}


def test_same_slug_and_name_twice_still_gets_distinct_ids(tmp_path):
    raw = tmp_path / "raw"
    shutil.copytree(FIX, raw)
    payload = json.loads((raw / "benchmarks.json").read_text(encoding="utf-8"))
    twin = copy.deepcopy(next(it for it in payload["data"] if it["source"] == "design-arena"))
    twin["elo"] -= 100
    twin["tournament_stats"]["total"] += 1  # Real case: two "GLM 5.1" entries with different tournament counts.
    payload["data"].append(twin)
    (raw / "benchmarks.json").write_text(json.dumps(payload), encoding="utf-8")
    out = OpenRouterAdapter().parse(raw)
    assert out.score_id.is_unique and validate_scores(out) == []


def test_scale_change_fails_closed(tmp_path):
    raw = tmp_path / "raw"
    shutil.copytree(FIX, raw)
    payload = json.loads((raw / "benchmarks.json").read_text(encoding="utf-8"))
    next(it for it in payload["data"] if it["source"] == "artificial-analysis")["intelligence_index"] = 0.65 * 1000
    (raw / "benchmarks.json").write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="outside 0-100"):
        OpenRouterAdapter().parse(raw)


def test_registry_uses_canonical_slugs_and_drops_variants_and_aliases():
    reg = OpenRouterAdapter().registry(FIX)
    assert list(reg.columns) == MODEL_COLUMNS and reg.raw_model.is_unique
    by_slug = reg.set_index("raw_model")
    assert by_slug.loc["google/gemini-4-neon-20261118", "display_name"] == "Gemini 4 Neon"  # Not "(batch)".
    assert by_slug.loc["meta/muse-ember-1.1-20261208", "display_name"] == "Muse Ember 1.1"  # Variant-only: label cut.
    assert reg.model_group.isna().all()  # A listing, not curated groups: resolve.py joins rows to groups by key.
    assert not reg.raw_model.str.startswith("~").any()  # Rolling "latest" aliases point at other models.
    assert by_slug.loc["google/gemini-4-argon-20261013", "organization"] == "google"
    assert reg.release_date.isna().all()  # `created` is the listing date, not a release date.


def test_usage_is_daily_tokens_without_the_other_bucket():
    use = OpenRouterAdapter().usage(FIX)
    assert "other" not in set(use.model_permaslug) and len(use) > 0
    assert use.total_tokens.dtype == "int64" and set(use.as_of) == {AS_OF}


def test_ids_do_not_change_when_tournament_counts_grow(tmp_path):
    # Review M4 #3: a daily-growing counter in the row key re-keyed every Design Arena row each day.
    raw = tmp_path / "raw"
    shutil.copytree(FIX, raw)
    before = OpenRouterAdapter().parse(raw)
    payload = json.loads((raw / "benchmarks.json").read_text(encoding="utf-8"))
    for it in payload["data"]:
        if it.get("source") == "design-arena":
            it["tournament_stats"]["total"] = (it["tournament_stats"].get("total") or 0) + 100
    (raw / "benchmarks.json").write_text(json.dumps(payload), encoding="utf-8")
    assert set(OpenRouterAdapter().parse(raw).score_id) == set(before.score_id)


def test_aa_states_no_effort_and_search_evals_read_run_config(tmp_path):
    raw = tmp_path / "raw"
    shutil.copytree(FIX, raw)
    payload = json.loads((raw / "benchmarks.json").read_text(encoding="utf-8"))
    search = next(it for it in payload["data"] if it.get("search_engine"))
    search["run_config"] = {"reasoning_effort": "High", "max_agent_turns": 30, "temperature": 1}
    (raw / "benchmarks.json").write_text(json.dumps(payload), encoding="utf-8")
    out = OpenRouterAdapter().parse(raw)
    assert set(out[out.raw_benchmark.str.startswith("artificial-analysis/")].reasoning_effort) == {"unknown"}
    row = out[
        (out.raw_model == search["model_permaslug"]) & (out.raw_benchmark == f"openrouter/{search['benchmark_type']}")
    ]
    assert list(row.reasoning_effort) == ["high"] and json.loads(row.extra.iloc[0])["max_agent_turns"] == 30
    assert out.n_samples.isna().all()  # total_tasks counts tasks across runs, not items.
