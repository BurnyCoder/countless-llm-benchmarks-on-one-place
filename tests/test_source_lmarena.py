"""Fixture tests for the LMArena adapter (tests/fixtures/lmarena = trimmed real Hugging Face download, 2026-12-09)."""

from __future__ import annotations

import shutil

import pandas as pd
import pytest

from llmbench.schema import validate_scores
from llmbench.sources.lmarena import SPLIT_FILE, SUBSETS, LMArenaAdapter, subset_url
from tests.conftest import FIXTURES

FIX = FIXTURES / "lmarena"


@pytest.fixture(scope="module")
def adapter():
    a = LMArenaAdapter()
    a.frame = a.parse(FIX)
    return a


@pytest.fixture(scope="module")
def df(adapter):
    return adapter.frame


def row(df, subset, name):
    hit = df[(df.raw_benchmark == subset) & (df.raw_model == name)]
    assert len(hit) == 1, (subset, name)
    return hit.iloc[0]


def test_rows_validate_and_cover_every_arena(df):
    assert validate_scores(df) == []
    assert set(df.raw_benchmark) == set(SUBSETS)
    assert df.score_id.is_unique


def test_only_overall_category_is_kept(df, adapter):
    # The fixture holds one non-overall row per subset ("Gemini 4 Hydrogen (High)" in `chinese`, rated 1600.7).
    assert not ((df.raw_benchmark == "text_style_control") & (df.raw_model == "Gemini 4 Hydrogen (High)")).any()
    assert adapter.notes["skipped"]["text_style_control"].startswith("1 non-overall")  # Visible in the status.


def test_bradley_terry_row_matches_the_parquet(df):
    r = row(df, "text_style_control", "Gemini 4 Carbon (High)")
    src = pd.read_parquet(FIX / "text_style_control" / SPLIT_FILE).set_index("model_name").loc["Gemini 4 Carbon (High)"]
    assert (r.value, r.ci_low, r.ci_high) == (src.rating, src.rating_lower, src.rating_upper)
    assert (r.unit, r.run_by, r.evaluator, r.eval_date) == ("elo", "maintainer", "LMArena", "2026-11-22")
    assert r.n_samples == int(src.vote_count) and r.reasoning_effort == "high"
    assert r.raw_org == "google" and r.raw_display_name == "Gemini 4 Carbon"


def test_configuration_in_the_display_name_becomes_columns(df):
    r = row(df, "text_style_control", "Claude Opus 4.5 (High, 32K, 20251101)")
    assert (r.reasoning_effort, r.snapshot, r.raw_display_name) == ("high", "20251101", "Claude Opus 4.5")
    r = row(df, "text_style_control", "Grok 4.20 Beta (Reasoning, 0309)")
    assert (r.reasoning_effort, r.snapshot) == ("thinking", "0309")


def test_agent_arena_uses_ips_scores(df):
    agent = df[df.raw_benchmark == "agent"]
    assert set(agent.unit) == {"score"}
    assert agent.value.between(-1, 1).all()  # IPS scores are centred on 0, not Elo-scale.
    assert agent.n_samples.notna().all()  # observation_count.


def test_missing_subset_fails_closed(tmp_path):
    shutil.copytree(FIX, tmp_path / "raw")
    (tmp_path / "raw" / "search" / SPLIT_FILE).unlink()
    with pytest.raises(FileNotFoundError, match="search"):
        LMArenaAdapter().parse(tmp_path / "raw")


def test_downloads_come_from_the_hugging_face_dataset_only():
    # The website's terms forbid scraping (plan, data-source table): every URL is the HF dataset's resolve endpoint.
    for subset in SUBSETS:
        assert subset_url(subset).startswith("https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset/resolve/")


def test_two_entries_with_one_display_name_both_survive(tmp_path):
    # Real case (webdev, 2026-12-08): "GPT-5.3-Codex (Codex Harness)" listed twice with different votes and ratings.
    raw = tmp_path / "raw"
    shutil.copytree(FIX, raw)
    path = raw / "webdev" / SPLIT_FILE
    wd = pd.read_parquet(path)
    twin = (
        wd[wd.category == "overall"]
        .head(1)
        .assign(rating=lambda d: d.rating - 30, vote_count=lambda d: d.vote_count / 2)
    )
    pd.concat([wd, twin]).to_parquet(path, index=False)
    out = LMArenaAdapter().parse(raw)
    name = twin.model_name.iloc[0]
    assert len(out[(out.raw_benchmark == "webdev") & (out.raw_model == name)]) == 2
    assert out.score_id.is_unique and validate_scores(out) == []


def test_harness_and_search_tool_become_settings():
    from llmbench.naming import parse_model_name

    p = parse_model_name("GPT-5.3-Codex (Codex Harness)")
    assert (p.key, p.scaffold) == ("gpt-5-3-codex", "Codex Harness")  # The adapter copies both into the row.


def test_every_row_cites_the_dataset_with_its_publish_date(adapter):
    assert not adapter.frame.attribution.str.contains("{as_of}", regex=False).any()  # Subsets differ in date.
    assert all(a.endswith(d) for a, d in zip(adapter.frame.attribution, adapter.frame.source_as_of, strict=True))


def test_fetch_downloads_the_files_of_the_recorded_commit(tmp_path):
    # Review M4 #10: files come from the sha saved in dataset_info.json, never a later push to main.
    import json

    from llmbench.sources.lmarena import SUBSETS, LMArenaAdapter

    class Recorder:
        def __init__(self):
            self.urls: list[str] = []

        def download(self, url, dest, headers=None):
            self.urls.append(url)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps({"sha": "abc123"}), encoding="utf-8")
            return dest

    http = Recorder()
    LMArenaAdapter().fetch(tmp_path, http)
    files = http.urls[1:]
    assert len(files) == len(SUBSETS) and all("/resolve/abc123/" in u for u in files)
