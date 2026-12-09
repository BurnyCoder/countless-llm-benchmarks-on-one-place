"""Golden tests for naming.parse_model_name using real raw names seen in upstream sources (2026-12-08)."""

from __future__ import annotations

import pytest

from llmbench.naming import label_effort, name_key, parse_model_name, pick_effort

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
    # Epoch thinking-budget suffix (_32K = 32k thinking tokens) hides the snapshot unless stripped first.
    ("claude-sonnet-4-20250514_32K", "claude-sonnet-4", "thinking", "20250514", None),
    ("gemini-2.5-pro_16K", "gemini-2-5-pro", "thinking", None, None),
    ("Llama-2-70b-hf", "llama-2-70b", None, None, None),  # Hugging Face weights-format suffix.
    ("gpt-4-32k", "gpt-4-32k", None, None, None),  # Context-length variant is a different model: kept.
]


def test_thinking_budget_tokens():
    assert parse_model_name("claude-sonnet-4-6_60K").budget == 60_000
    assert parse_model_name("claude-sonnet-4-6_high").budget is None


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


@pytest.mark.parametrize(
    ("label", "effort"),
    [
        ("Claude Opus 4.6 (120K, Max)", "max"),
        ("DeepSeek-V3.2 (Thinking)", "thinking"),
        ("Claude Fable 5 (Adaptive Reasoning, Max Effort, Opus 4.8 Fallback)", "max"),
        ("DeepSeek V4 Pro 0813 (Non-reasoning)", "none"),
        ("Qwen3 (no thinking)", "none"),
        ("GPT-5 (X-High)", "xhigh"),
        ("Gemini 2.0 Flash (Dec 2024)", None),
        ("Llama (follow-up, highway)", None),  # Word boundaries: no "low"/"high" inside other words.
        ("claude-opus-4-6 (Non-Thinking)", "none"),  # Real Epoch label; negations are checked before "thinking".
        ("X (Thinking disabled)", "none"),
        ("X (no reasoning)", "none"),
        ("X (non-thinking mode)", "none"),
        ("X (Extra High)", "xhigh"),
        ("X (Adaptive/Max)", "max"),
        ("X (low latency)", None),  # A level word must fill a whole comma/semicolon/slash-separated token.
        ("X (Max tokens 64K)", None),
        ("X (High-res images)", None),
        ("X (Cut-off 2024)", None),
        ("X (Thinking, 32K)", "thinking"),
        (None, None),
    ],
)
def test_label_effort(label, effort):
    assert label_effort(label) == effort


def test_pick_effort_prefers_explicit_level():
    assert pick_effort(None, "thinking", "max") == "max"
    assert pick_effort("high", "thinking", "low") == "high"
    assert pick_effort(None, "thinking", None) == "thinking"
    assert pick_effort(None, None, None) is None
    assert pick_effort(None, "unknown", "thinking") == "thinking"  # The label says more than "unknown".


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("claude-opus-4-5-20251101-thinking", "thinking"),  # HLE names thinking runs with a suffix, no brackets.
        ("o3-mini_reasoning", "thinking"),
        ("Gemini 2.0 Flash Thinking (January 2025)", None),  # A model *named* Thinking, not a mode label.
        ("claude-4.6-opus-no-thinking", "none"),  # ALE-Bench label: reasoning explicitly off, not on.
        ("qwen3-235b-a22b-non-thinking", "none"),
        ("model_nothinking", "none"),
    ],
)
def test_label_effort_dash_suffix(label, expected):
    assert label_effort(label) == expected
