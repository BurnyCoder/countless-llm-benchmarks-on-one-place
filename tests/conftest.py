"""Shared pytest fixtures.

Global context:
    Tests must never touch the real repository data, the user's real .env, or the network.
    `tmp_root` builds a throwaway project root and points LLMBENCH_ROOT at it, so every module
    that calls `find_root()` / `paths()` operates inside the temp directory.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from llmbench import settings as settings_mod

FIXTURES = Path(__file__).parent / "fixtures"  # Trimmed real payloads per source (added per adapter).


@pytest.fixture
def tmp_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A temporary project root with a pyproject marker; env secrets cleared; settings cache reset."""
    (tmp_path / "pyproject.toml").write_text("[project]\nname='tmp'\n", encoding="utf-8")
    monkeypatch.setenv("LLMBENCH_ROOT", str(tmp_path))
    for key in settings_mod.SECRET_KEYS + settings_mod.SWITCH_KEYS:
        monkeypatch.delenv(key, raising=False)  # Isolate from the developer's / CI environment.
    settings_mod.get_settings.cache_clear()
    yield tmp_path
    settings_mod.get_settings.cache_clear()
