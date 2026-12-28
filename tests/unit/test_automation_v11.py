from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from reimburse_atlas.automation import (
    automation_control_records,
    classify_action_pin,
    scan_workflow_uses,
    workflow_policy_records,
    workflow_policy_summary,
)


def test_classify_action_pin_variants() -> None:
    assert classify_action_pin("actions/checkout@" + "a" * 40) == "sha"
    assert classify_action_pin("actions/checkout@v6") == "major"
    assert classify_action_pin("owner/action@v1.2.3") == "minor"
    assert classify_action_pin("owner/action@main") == "floating"
    assert classify_action_pin("./.github/actions/local") == "local"
    assert classify_action_pin("docker://alpine:latest") == "docker"


def test_workflow_policy_records_detect_checkout_and_permissions(tmp_path: Path) -> None:
    workflow_dir = tmp_path / ".github" / "workflows"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "ci.yml").write_text(
        """
name: CI
on: [push]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
        with:
          persist-credentials: false
      - uses: prefix-dev/setup-pixi@v0.10.0
""".strip()
        + "\n",
        encoding="utf-8",
    )
    uses = scan_workflow_uses(tmp_path)
    assert [record.pin_class for record in uses] == ["major", "minor"]
    policies = workflow_policy_records(tmp_path)
    summary = workflow_policy_summary(policies)
    assert summary["fail"] == 0
    assert any(
        record.gate == "checkout_persist_credentials_false" and record.status == "pass"
        for record in policies
    )
    assert any(
        record.gate == "action_reference_pinning" and record.status == "warn" for record in policies
    )


def test_workflow_policy_records_flag_missing_permissions(tmp_path: Path) -> None:
    workflow_dir = tmp_path / ".github" / "workflows"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "release.yml").write_text(
        """
name: Release
on: [push]
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@main
""".strip()
        + "\n",
        encoding="utf-8",
    )
    policies = workflow_policy_records(tmp_path)
    assert any(
        record.gate == "explicit_permissions" and record.status == "warn" for record in policies
    )
    assert any(
        record.gate == "action_reference_pinning" and record.status == "fail" for record in policies
    )


def test_automation_controls_are_stable_for_repo_root() -> None:
    root = Path(__file__).resolve().parents[2]
    controls = automation_control_records(root)
    ids = {record.id for record in controls}
    expected = {
        "ci_python_quality",
        "renovate",
        "dependabot",
        "data_publication_gates",
        "local_quality_orchestrator",
    }
    assert expected <= ids


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("pixi run coverage", "implemented"),
        ("pixi run --locked coverage", "implemented"),
        ("pixi run --locked coverage-report", "partial"),
        ("echo coverage", "partial"),
    ],
)
def test_python_quality_control_recognises_coverage_task(
    tmp_path: Path, command: str, expected: str
) -> None:
    workflow_dir = tmp_path / ".github" / "workflows"
    workflow_dir.mkdir(parents=True)
    (workflow_dir / "ci.yml").write_text(f"jobs:\n  test:\n    steps:\n      - run: {command}\n")
    control = next(
        row for row in automation_control_records(tmp_path) if row.id == "ci_python_quality"
    )
    assert control.status == expected


def test_local_maintenance_requires_owner_dispatch_and_explicit_publication() -> None:
    root = Path(__file__).resolve().parents[2]
    path = ".github/workflows/local-agent-maintenance.yml"
    workflow = yaml.safe_load((root / path).read_text(encoding="utf-8"))
    events = workflow.get("on", workflow.get(True))  # YAML 1.1 parses "on" as True.
    assert set(events) == {"workflow_dispatch"}
    inputs = events["workflow_dispatch"]["inputs"]
    assert inputs["dry_run"]["default"] is True
    assert inputs["allow_write_branch"]["default"] is False

    assert workflow["permissions"] == {}
    assert set(workflow["jobs"]) == {"maintain"}
    job = workflow["jobs"]["maintain"]
    assert job["if"].split(" && ") == [
        "github.event.repository.private == false",
        "github.repository_owner_id == '15080672'",
        "github.actor_id == github.repository_owner_id",
        "github.triggering_actor == github.repository_owner",
        "github.ref == format('refs/heads/{0}', github.event.repository.default_branch)",
    ]
    assert "secrets" not in job
    assert job["permissions"] == {"contents": "write", "issues": "read", "pull-requests": "read"}
    options = job["with"]
    assert options["dry_run"] == "${{ inputs.dry_run != false }}"
    assert options["allow_write_branch"] == "${{ inputs.allow_write_branch == true }}"
    assert options["runner_os"] == "ubuntu-latest"
    (call,) = [record for record in scan_workflow_uses(root) if record.workflow == path]
    assert (
        call.action
        == "edithatogo/repository-standards/.github/workflows/local-agent-maintenance.yml"
    )
    assert call.pin_class == "sha"
    assert call.ref == options["standards_ref"]
