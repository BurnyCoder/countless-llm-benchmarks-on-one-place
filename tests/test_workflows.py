"""Static checks of the GitHub Actions workflows (M3): triggers, permissions, deploy wiring, injection safety.

Global context:
    The daily refresh commits data to main and deploys the site without a human in the loop, so the properties
    that keep it safe are tested here instead of only being reviewed once: dispatch inputs never reach a shell
    line through `${{ }}` (GitHub's script-injection guidance), each job asks for the least permissions it needs,
    and the deploy builds exactly the commit the refresh made.
    Sources: https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#understanding-the-risk-of-script-injections
    https://docs.github.com/en/actions/sharing-automations/reusing-workflows (workflow_call inputs, caller permissions)
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def load(name: str) -> dict:
    wf = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    wf["on"] = wf.pop(True, wf.get("on"))  # YAML 1.1 reads the bare key `on` as boolean True.
    return wf


def steps(wf: dict) -> list[dict]:
    return [s for job in wf["jobs"].values() for s in job.get("steps", [])]


def test_refresh_runs_daily_and_on_demand_with_the_planned_inputs():
    on = load("refresh.yml")["on"]
    assert on["schedule"] == [{"cron": "23 4 * * *"}]  # Plan: daily at 04:23 UTC.
    assert set(on["workflow_dispatch"]["inputs"]) == {"only", "force_fail", "accept_drop"}


def test_refresh_commits_with_write_access_and_deploys_its_own_commit():
    wf = load("refresh.yml")
    assert wf["jobs"]["refresh"]["permissions"] == {"contents": "write"}
    deploy = wf["jobs"]["deploy"]
    assert deploy["uses"] == "./.github/workflows/deploy.yml"
    assert deploy["needs"] == "refresh" and "changed" in deploy["if"]
    assert deploy["with"]["ref"] == "${{ needs.refresh.outputs.sha }}"
    assert deploy["permissions"] == {"contents": "read", "pages": "write", "id-token": "write"}


def test_deploy_builds_the_requested_ref_and_publishes_site_dist():
    wf = load("deploy.yml")
    assert "ref" in wf["on"]["workflow_call"]["inputs"] and "push" in wf["on"]
    checkout = next(s for s in steps(wf) if s.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["ref"] == "${{ inputs.ref || github.sha }}"
    upload = next(s for s in steps(wf) if s.get("uses", "").startswith("actions/upload-pages-artifact@"))
    assert upload["with"]["path"] == "site/dist"
    assert any(s.get("uses", "").startswith("actions/deploy-pages@") for s in steps(wf))


@pytest.mark.parametrize("name", ["ci.yml", "refresh.yml", "deploy.yml"])
def test_no_expression_is_pasted_into_a_shell_line(name):
    # Untrusted or user-supplied values go through env:, never straight into `run:` (script injection).
    for step in steps(load(name)):
        assert not re.search(r"\$\{\{\s*(inputs|github\.event)\.", step.get("run", "")), step.get("name")


@pytest.mark.parametrize("name", ["ci.yml", "refresh.yml", "deploy.yml"])
def test_actions_are_pinned_to_a_version(name):
    for step in steps(load(name)):
        if uses := step.get("uses"):
            assert re.search(r"@v\d", uses), uses
