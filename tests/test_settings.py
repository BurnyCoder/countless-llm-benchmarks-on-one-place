"""Tests for settings.py: secret loading precedence, key allow-list, duplicate warnings, YAML settings."""

from __future__ import annotations

import logging

import pytest

from llmbench.settings import find_root, get_settings, load_secrets, mask


def test_find_root_uses_env_override(tmp_root):
    assert find_root() == tmp_root.resolve()


def test_load_secrets_reads_only_allowed_keys(tmp_root):
    (tmp_root / ".env").write_text("OPENROUTER_API_KEY=abc\nUNRELATED_WALLET_KEY=xyz\n", encoding="utf-8")
    secrets = load_secrets(tmp_root)
    assert secrets == {"OPENROUTER_API_KEY": "abc"}  # Unrelated credentials are never loaded.


def test_process_env_overrides_dotenv(tmp_root, monkeypatch):
    (tmp_root / ".env").write_text("HF_TOKEN=from_file\n", encoding="utf-8")
    monkeypatch.setenv("HF_TOKEN", "from_env")
    assert load_secrets(tmp_root)["HF_TOKEN"] == "from_env"


def test_duplicate_key_warns_and_last_wins(tmp_root, caplog):
    (tmp_root / ".env").write_text("OPENROUTER_API_KEY=first\nOPENROUTER_API_KEY=second\n", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        secrets = load_secrets(tmp_root)
    assert secrets["OPENROUTER_API_KEY"] == "second"  # python-dotenv semantics: last occurrence wins.
    assert "defined more than once" in caplog.text
    assert "first" not in caplog.text and "second" not in caplog.text  # Values never logged.


def test_unparseable_lines_do_not_crash(tmp_root):
    (tmp_root / ".env").write_text("bare-secret-without-name\nHF_TOKEN=ok\n", encoding="utf-8")
    assert load_secrets(tmp_root)["HF_TOKEN"] == "ok"


def test_mask_never_reveals_value():
    assert mask("supersecret") == "set (len 11)"
    assert mask(None) == "missing"


def test_settings_defaults_without_yaml(tmp_root):
    s = get_settings()
    assert s.seed == 20261208 and s.gates.min_row_ratio == pytest.approx(0.70)


def test_settings_yaml_override(tmp_root):
    (tmp_root / "config").mkdir()
    (tmp_root / "config" / "settings.yaml").write_text("seed: 7\ngates:\n  stale_days: 3\n", encoding="utf-8")
    s = get_settings()
    assert s.seed == 7 and s.gates.stale_days == 3 and s.gates.min_row_ratio == pytest.approx(0.70)


def test_repo_settings_yaml_is_valid():
    """The committed config/settings.yaml must validate (guards against typos in methodology config)."""
    get_settings.cache_clear()
    s = get_settings()
    assert abs(sum(s.popularity_weights.values()) - 1.0) < 1e-9  # Popularity weights must sum to 1.
    get_settings.cache_clear()
