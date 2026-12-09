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


def test_refresh_runs_fetch_then_build_and_passes_force(monkeypatch, tmp_root):
    import llmbench.fetch
    from llmbench import pipeline

    calls = []
    monkeypatch.setattr(
        llmbench.fetch, "run_fetch", lambda only, offline, force: calls.append(("fetch", only, force)) or {}
    )
    monkeypatch.setattr(pipeline, "cmd_build", lambda args: calls.append(("build", args.force)) or 0)
    assert main(["refresh", "--only", "epoch", "--force"]) == 0
    assert calls == [("fetch", {"epoch"}, True), ("build", True)]


def test_refresh_fails_when_build_fails(monkeypatch, tmp_root):
    import llmbench.fetch
    from llmbench import pipeline

    monkeypatch.setattr(llmbench.fetch, "run_fetch", lambda only, offline, force: {})
    monkeypatch.setattr(pipeline, "cmd_build", lambda args: 1)  # Global gate failed: nothing to commit or deploy.
    assert main(["refresh"]) == 1


def test_status_prints_markdown(tmp_root, capsys):
    assert main(["status"]) == 0
    assert "No source has run yet" in capsys.readouterr().out
