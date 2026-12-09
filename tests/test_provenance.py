"""Tests for provenance.classify_run_by and is_permissive."""

from __future__ import annotations

import pytest

from llmbench.provenance import classify_run_by, host_of, is_permissive


@pytest.mark.parametrize(
    ("url", "default", "expected"),
    [
        ("https://www.anthropic.com/news/claude-fable", "maintainer", "developer"),
        ("https://assets.anthropic.com/m/x.pdf", "maintainer", "developer"),
        ("https://openai.com/index/gpt-6-astra/", "maintainer", "developer"),
        ("https://artificialanalysis.ai/evaluations", "maintainer", "third_party"),
        ("https://crfm.stanford.edu/helm/", "maintainer", "third_party"),
        ("https://arxiv.org/abs/2402.01234", "maintainer", "unknown"),
        ("https://arcprize.org/leaderboard", "maintainer", "maintainer"),
        ("https://www.jmlr.org/papers/volume24/22-1144/22-1144.pdf", "maintainer", "unknown"),  # PaLM paper.
        ("https://proceedings.neurips.cc/paper/2023/x.pdf", "maintainer", "unknown"),
        ("https://storage.googleapis.com/deepmind-media/gemini/gemini_v1_5_report.pdf", "maintainer", "developer"),
        ("https://storage.googleapis.com/other-bucket/x.pdf", "unknown", "unknown"),
        ("https://inflection.ai/blog/inflection-1", "maintainer", "developer"),
        ("https://livebench.ai/", "unknown", "maintainer"),
        ("", "maintainer", "maintainer"),
        (None, "third_party", "third_party"),
        ("not a url", "maintainer", "maintainer"),
    ],
)
def test_classify_run_by(url, default, expected):
    assert classify_run_by(url, default) == expected


def test_host_strips_www():
    assert host_of("https://www.tbench.ai/leaderboard") == "tbench.ai"


def test_permissive_hosts():
    assert is_permissive("https://livebench.ai/")
    assert is_permissive("https://arena.ai/leaderboard")
    assert not is_permissive("https://arcprize.org/leaderboard")  # Terms forbid systematic reuse.
    assert not is_permissive(None)
