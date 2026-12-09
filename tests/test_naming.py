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
    # LMArena display names (lmarena-ai/leaderboard-dataset, text_style_control, 2026-11-22): a trailing group of
    # comma-separated effort / budget / snapshot tokens is configuration, not part of the model's name.
    ("Gemini 4 Carbon (High)", "gemini-4-carbon", "high", None, None),
    ("Claude Opus 4.5 (High, 32K, 20251101)", "claude-opus-4-5", "high", "20251101", None),
    ("Claude Opus 4.1 (Thinking 16K, 20250805)", "claude-opus-4-1", "thinking", "20250805", None),
    ("Grok 4.20 Beta (Reasoning, 0309)", "grok-4-20-beta", "thinking", "0309", None),
    ("GPT-5.2 Chat (20260210)", "gpt-5-2-chat", None, "20260210", None),
    ("ERNIE-5.0-Preview (1203)", "ernie-5-0-preview", None, "1203", None),
    ("GPT-4.5 Preview (2025-02-27)", "gpt-4-5-preview", None, "2025-02-27", None),
    ("DeepSeek-V4.1-Flash-20260910 (Max)", "deepseek-v4-1-flash", "max", "20260910", None),
    ("Kimi K2.5 (Thinking)", "kimi-k2-5", "thinking", None, None),
    ("Qwen3-235B-A22B-Instruct (2507)", "qwen3-235b-a22b-instruct", None, "2507", None),
    ("Gemini 2.5 Flash-Lite Preview (Non-Thinking, 09-2025)", "gemini-2-5-flash-lite-preview", "none", "09-2025", None),
    ("Gemini 2.5 Flash-Lite Preview (Thinking, 06-17)", "gemini-2-5-flash-lite-preview", "thinking", "06-17", None),
    ("amazon-nova-experimental-chat (26-02-10)", "amazon-nova-experimental-chat", None, "26-02-10", None),
    ("Step-1o Turbo (202506)", "step-1o-turbo", None, "202506", None),
    ("Gemini 1.5 Pro (002)", "gemini-1-5-pro", None, "002", None),
    ("Phi-3 Mini 4K Instruct (June 2024)", "phi-3-mini-4k-instruct", None, "June 2024", None),
    # Any unknown token keeps the whole group in the name (a missed merge, never a wrong one): precision tags, modes
    # such as "Instant" (also a model name: "GPT-5.5 Instant"), and a bare "(32K)", which may be a context length.
    ("Llama 3.1 405B Instruct (BF16)", "llama-3-1-405b-instruct-bf16", None, None, None),
    ("Kimi K2.5 (Instant)", "kimi-k2-5-instant", None, None, None),
    ("Reka Flash 21B (Online, 20240226)", "reka-flash-21b-online-20240226", None, None, None),
    ("GPT-4 (32K)", "gpt-4-32k", None, None, None),
    ("Claude Fable 5.2 (Max, Default Fallback)", "claude-fable-5-2-max-default-fallback", None, None, None),
]


def test_thinking_budget_tokens():
    assert parse_model_name("claude-sonnet-4-6_60K").budget == 60_000
    assert parse_model_name("Claude Opus 4.5 (High, 32K, 20251101)").budget == 32_000
    assert parse_model_name("Claude Opus 4.1 (Thinking 16K, 20250805)").budget == 16_000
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


@pytest.mark.parametrize(
    ("raw", "key", "effort", "scaffold", "tools"),
    [
        ("GPT-5.6 Sol (xHigh, Codex Harness)", "gpt-5-6-sol", "xhigh", "Codex Harness", None),
        ("GPT-5.3-Codex (Codex Harness)", "gpt-5-3-codex", None, "Codex Harness", None),
        ("Claude Opus 4.6 (Search)", "claude-opus-4-6", None, None, "web search"),
        ("GPT-5.2 (Search, Non-Reasoning)", "gpt-5-2", "none", None, "web search"),
        ("Gemini 3.1 Pro (Grounding)", "gemini-3-1-pro", None, None, "search grounding"),
    ],
)
def test_harness_and_search_labels_become_settings(raw, key, effort, scaffold, tools):
    # LMArena names (webdev and search arenas, 2026-12-09): the harness or search tool is a setting of the same model.
    p = parse_model_name(raw)
    assert (p.key, p.effort, p.scaffold, p.tools) == (key, effort, scaffold, tools)


def test_word_final_plus_is_part_of_the_name():
    assert name_key("Command R+") == "command-r-plus" != name_key("Command R")
    assert parse_model_name("Command R+ (08-2024)").key == "command-r-plus"
    assert name_key("Chat-Uni-Vi-7B-v1.5 + 100k SG-WV") == "chat-uni-vi-7b-v1-5-100k-sg-wv"  # A joining "+" is not.
    # Review M4 #13: a "+" before a separator other than space or bracket ends the word too.
    assert name_key("command-r+-08-2024") == name_key("command-r+_x").removesuffix("-x") + "-08-2024"
    assert name_key("c4ai-command-r+.v2") == "c4ai-command-r-plus-v2" and name_key("r+/b") == "r-plus-b"


@pytest.mark.parametrize(
    ("a", "b", "same"),
    [
        ("0125", "2025-01-25", True),  # mmdd fits the ISO date.
        ("0919", "2025-01-25", False),  # Qwen-Max (0919) is not Qwen2.5-Max (2025-01-25): review M4 #1.
        ("1106", "0125", False),
        ("08-2024", "2024-08-30", True),  # mm-yyyy fits a day in that month.
        ("20250226", "2025-02-26", True),
        ("2507", "2025-07-15", True),  # yymm
        ("2507", "2024-07-15", False),
        ("June 2024", "2024-06-18", True),
        ("002", "001", False),  # Not dates: must be equal.
        (None, "2025-01-25", True),  # A missing date fits anything (decided by the caller).
    ],
)
def test_snapshots_compatible(a, b, same):
    from llmbench.naming import snapshots_compatible

    assert snapshots_compatible(a, b) is same
