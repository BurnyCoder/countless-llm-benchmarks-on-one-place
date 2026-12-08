"""Tests for the CLI orchestrator: help, info command, log file creation, secret masking."""

from __future__ import annotations

import pytest

from llmbench.pipeline import main


def test_help_exits_zero(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--help"])
    assert exc.value.code == 0
    assert "info" in capsys.readouterr().out


def test_info_writes_timestamped_log_and_masks_secrets(tmp_root):
    (tmp_root / ".env").write_text("OPENROUTER_API_KEY=sk-or-THISMUSTNOTLEAK\n", encoding="utf-8")
    assert main(["info"]) == 0
    logs = list((tmp_root / "logs").glob("*_info.log"))
    assert len(logs) == 1  # One log file per invocation, named <UTC stamp>_<command>.log.
    text = logs[0].read_text(encoding="utf-8")
    assert "OPENROUTER_API_KEY" in text and "set (len" in text
    assert "THISMUSTNOTLEAK" not in text  # The secret value never reaches the log.
