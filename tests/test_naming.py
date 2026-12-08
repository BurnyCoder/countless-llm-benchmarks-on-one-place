"""Golden tests for naming.parse_model_name using real raw names seen in upstream sources (2026-12-08)."""

from __future__ import annotations

import pytest

from llmbench.naming import name_key, parse_model_name

CASES = [
    # (raw name, expected key, effort, snapshot, provider)
    ("claude-fable-5-1_xhigh", "claude-fable-5-1", "xhigh", None, None),
    ("gpt-5-mini-2025-08-07_high", "gpt-5-mini", "high", "2025-08-07", None),
    ("claude-3-7-sonnet-20250219", "claude-3-7-sonnet", None, "20250219", None),
    ("gpt-6-astra_promax", "gpt-6-astra-pro", "max", None, None),
    ("gpt-5.6-sol_prounknown", "gpt-5-6-sol-pro", "unknown", None, None),
    ("accounts/fireworks/models/kimi-k2-thinking", "kimi-k2-thinking", None, None, "fireworks"),
    ("/HFEndpoint/Llama 2-70B", "llama-2-70b", None, None, "hfendpoint"),
    ("Qwen3-235B-A22B-Thinking-2507", "qwen3-235b-a22b-thinking", None, "2507", None),
    ("gemini-2.5-flash-preview-09-2025", "gemini-2-5-flash-preview", None, "09-2025", None),
    ("gpt-4-0613", "gpt-4", None, "0613", None),
    ("Claude Fable 5 (XHigh)", "claude-fable-5", "xhigh", None, None),
    ("gemini-3.1-pro-preview (thinking high)", "gemini-3-1-pro-preview", "high", None, None),
    ("DeepSeek-V3.1_thinking", "deepseek-v3-1", "thinking", None, None),
    ("anthropic/claude-opus-4.5", "claude-opus-4-5", None, None, "anthropic"),
    ("o3-mini-2025-01-31_high", "o3-mini", "high", "2025-01-31", None),
]


@pytest.mark.parametrize(("raw", "key", "effort", "snapshot", "provider"), CASES)
def test_parse_model_name(raw, key, effort, snapshot, provider):
    p = parse_model_name(raw)
    assert (p.key, p.effort, p.snapshot, p.provider) == (key, effort, snapshot, provider)


def test_dots_and_dashes_agree():
    assert name_key("claude-opus-4.5") == name_key("claude-opus-4-5")


@pytest.mark.parametrize(
    ("a", "b"), [("gpt-4o", "gpt-4"), ("gemini-3.1-pro", "gemini-3.5-pro"), ("llama-8b", "llama-70b")]
)
def test_numeric_tokens_are_preserved(a, b):
    assert name_key(a) != name_key(b)  # Guards against merging different models.


def test_model_sizes_are_not_snapshots():
    assert parse_model_name("open_llama_7b").snapshot is None
    assert parse_model_name("phi-1_5").key == "phi-1-5"
