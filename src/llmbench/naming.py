"""Pure functions that normalise raw model names and pull out configuration attributes.

Global context:
    Every leaderboard spells models differently, e.g. Epoch `claude-fable-5-1_xhigh`, LMArena
    `claude-opus-4-5-20251101-thinking-32k`, OpenRouter `anthropic/claude-opus-4.5`. Entity
    resolution (resolve.py) needs (a) a normalised *key* to look names up and (b) the
    configuration attributes (reasoning effort, dated snapshot, hosting provider) that must be
    stored as separate columns and never baked into the canonical model ID. This follows the
    practice of treating effort as a parameter rather than a distinct model
    (https://github.github.com/gh-aw/specs/model-alias-specification/).

Local explanation:
    `parse_model_name(raw)` -> ParsedName(key, effort, snapshot, provider). It is deterministic,
    has no I/O and is exhaustively unit-tested with real names (tests/test_naming.py).
    `name_key(text)` is the normalisation used for every lookup key on both sides of a match.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Reasoning-effort vocabulary used across providers (OpenAI: minimal..xhigh; Anthropic/Epoch also use max;
# Epoch uses `unknown` when the effort was not disclosed; `thinking` marks a thinking-mode variant).
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "unknown", "thinking")
_EFFORT_ALT = "|".join(sorted(EFFORTS, key=len, reverse=True))  # Longest first so "xhigh" beats "high".

# Hosting-provider path prefixes seen in Epoch model versions (e.g. accounts/fireworks/models/glm-4p6).
_PROVIDER_PREFIX = re.compile(r"^(?:/?hfendpoint/|accounts/(?P<acct>[^/]+)/models/|(?P<p>[a-z0-9-]+)/)", re.I)
# Epoch-style trailing effort: `_xhigh`, or `_pro<effort>` meaning the "Pro" product at that effort.
_EPOCH_EFFORT = re.compile(rf"_(?P<pro>pro)?(?P<effort>{_EFFORT_ALT})$", re.I)
# Parenthesised effort in display names: "Claude Fable 5 (XHigh)", "gemini-3.1-pro (thinking high)".
_PAREN_EFFORT = re.compile(rf"\s*\((?:thinking\s+)?(?P<effort>{_EFFORT_ALT})\)\s*$", re.I)
# Dated snapshots: -2025-08-07, -20250807, -09-2025 (Gemini mm-yyyy), -2507 (Qwen yymm), -0613 (OpenAI mmdd).
_SNAPSHOT = re.compile(
    r"[-_](?P<snap>20\d{2}-\d{2}-\d{2}|20\d{6}|\d{2}-20\d{2}|2[4-9](?:0[1-9]|1[0-2])|0[1-9][0-3]\d|1[0-2][0-3]\d)$"
)


@dataclass(frozen=True)
class ParsedName:
    """Result of parsing one raw model name."""

    key: str  # Normalised lookup key without effort/snapshot/provider, e.g. "claude-opus-4-5".
    effort: str | None  # One of EFFORTS, or None when the name carries no effort marker.
    snapshot: str | None  # Raw snapshot token, e.g. "2025-08-07"; None if absent.
    provider: str | None  # Hosting provider prefix (fireworks, hfendpoint, openai...), if any.
    pro: bool = False  # True for Epoch's `_pro<effort>` suffix (separate "Pro" product).


def name_key(text: str) -> str:
    """Normalise free text to a lookup key: lowercase, unify separators, dots->dashes, trim dashes.

    Dots become dashes so `claude-opus-4.5` (OpenRouter) and `claude-opus-4-5` (Anthropic API) agree;
    numeric tokens are preserved so guards like 4o != 4 and 3.1 != 3.5 still hold.
    """
    s = text.strip().lower()
    s = s.replace("’", "'").replace("'", "")  # Drop apostrophes: "o1's" style noise.
    s = re.sub(r"[\s_./:+()\[\],]+", "-", s)  # Any separator run -> single dash.
    s = re.sub(r"-{2,}", "-", s)
    return s.strip("-")


def parse_model_name(raw: str) -> ParsedName:
    """Split a raw model name into (key, effort, snapshot, provider). Never raises on odd input."""
    s = raw.strip()
    provider = None
    if m := _PROVIDER_PREFIX.match(s):  # Strip one hosting/provider prefix.
        provider = (m.group("acct") or m.group("p") or "hfendpoint").lower()
        s = s[m.end() :]
    effort, pro = None, False
    if m := _EPOCH_EFFORT.search(s):  # Epoch convention: model_version + "_" + effort.
        effort, pro = m.group("effort").lower(), bool(m.group("pro"))
        s = s[: m.start()]
    elif m := _PAREN_EFFORT.search(s):  # Display-name convention: "Name (High)".
        effort = m.group("effort").lower()
        s = s[: m.start()]
    snapshot = None
    if m := _SNAPSHOT.search(s):  # Trailing dated snapshot.
        snapshot = m.group("snap")
        s = s[: m.start()]
    key = name_key(s)
    if pro:  # `gpt-6-astra_promax` is GPT-6 Astra **Pro** at max effort -> distinct product key.
        key = f"{key}-pro"
    return ParsedName(key=key, effort=effort, snapshot=snapshot, provider=provider, pro=pro)
