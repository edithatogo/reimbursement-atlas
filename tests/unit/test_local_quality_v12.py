from __future__ import annotations

import sys
from pathlib import Path

from reimburse_atlas.local_quality import (
    QualityGateSpec,
    default_quality_gate_specs,
    run_quality_gate,
    run_quality_gate_profile,
    specs_for_profile,
    summarise_quality_gate_run,
    write_quality_gate_run,
)


def test_default_quality_gate_profiles_include_core_checks() -> None:
    specs = default_quality_gate_specs(Path.cwd())
    ids = {spec.id for spec in specs}
    assert {"ruff_check", "pytest_coverage", "dashboard_build", "pip_audit_strict"} <= ids
    ci_ids = {spec.id for spec in specs_for_profile("ci", root=Path.cwd())}
    assert "pip_audit_strict" not in ci_ids
    assert "dashboard_build" in ci_ids
    for spec in specs:
        if spec.command[:2] == ("uv", "run"):
            assert "--locked" in spec.command


def test_quality_gate_dry_run_is_skipped(tmp_path: Path) -> None:
    spec = QualityGateSpec(
        id="dry_run_gate",
        category="test",
        command=(sys.executable, "-c", "raise SystemExit(1)"),
        cwd=".",
        profiles=("quick",),
    )
    record = run_quality_gate(spec, root=tmp_path, dry_run=True)
    assert record.status == "skipped"
    assert record.return_code is None
    assert record.cwd == "."


def test_quality_gate_classifies_success_and_failure(tmp_path: Path) -> None:
    success = QualityGateSpec(
        id="success",
        category="test",
        command=(sys.executable, "-c", "print('ok')"),
        cwd=".",
        profiles=("quick",),
    )
    failure = QualityGateSpec(
        id="failure",
        category="test",
        command=(
            sys.executable,
            "-c",
            "import sys; print('diagnostic', file=sys.stderr); raise SystemExit(3)",
        ),
        cwd=".",
        profiles=("quick",),
    )
    assert run_quality_gate(success, root=tmp_path).status == "passed"
    assert run_quality_gate(success, root=tmp_path).stdout_excerpt == ""
    failed = run_quality_gate(failure, root=tmp_path)
    assert failed.status == "failed"
    assert failed.return_code == 3
    assert failed.cwd == "."
    assert failed.stderr_excerpt == "diagnostic"


def test_quality_gate_summary_tracks_blocking_failures() -> None:
    records, summary = run_quality_gate_profile("quick", dry_run=True)
    assert records
    assert summary.skipped == len(records)
    assert summary.blocking_failures == len(records)
    assert not summary.release_ready
    overridden = summarise_quality_gate_run([], profile="quick")
    assert overridden.release_ready


def test_quality_gate_as_rows_and_write(tmp_path: Path) -> None:
    spec = QualityGateSpec(
        id="row_gate",
        category="test",
        command=(sys.executable, "-c", "print('ok')"),
        profiles=("quick",),
    )
    record = run_quality_gate(spec, root=tmp_path)
    summary = summarise_quality_gate_run([record], profile="quick")
    paths = write_quality_gate_run([record], summary, output_dir=tmp_path / "quality")
    assert spec.as_row()["profiles"] == "quick"
    assert record.as_row()["status"] == "passed"
    assert summary.as_row()["release_ready"] is True
    assert all(path.exists() for path in paths)


def test_quality_gate_classifies_missing_tool_and_timeout(tmp_path: Path) -> None:
    missing = QualityGateSpec(
        id="missing",
        category="test",
        command=("definitely-not-a-real-executable-xyz",),
        profiles=("quick",),
    )
    assert run_quality_gate(missing, root=tmp_path).status == "missing_tool"

    timeout = QualityGateSpec(
        id="timeout",
        category="test",
        command=(sys.executable, "-c", "import time; time.sleep(1)"),
        timeout_seconds=0,
        profiles=("quick",),
    )
    assert run_quality_gate(timeout, root=tmp_path).status == "timed_out"


def test_failed_gate_excerpt_keeps_failure_summary_and_redacts_paths(tmp_path: Path) -> None:
    output = "test progress " + "." * 1400 + f" FAILED diagnostic at {tmp_path}/input"
    spec = QualityGateSpec(
        id="long_failure",
        category="test",
        command=(sys.executable, "-c", f"print({output!r}); raise SystemExit(1)"),
        profiles=("quick",),
    )
    record = run_quality_gate(spec, root=tmp_path)
    assert record.status == "failed"
    assert record.stdout_excerpt.startswith("test progress")
    assert "FAILED diagnostic at <repo>/input" in record.stdout_excerpt
    assert str(tmp_path) not in record.stdout_excerpt
    assert len(record.stdout_excerpt) <= 1000


def test_quality_gate_profile_executes_custom_dry_run() -> None:
    records, summary = run_quality_gate_profile("nightly", dry_run=True)
    assert records
    assert summary.gate_count == len(records)
    assert summary.skipped == len(records)
