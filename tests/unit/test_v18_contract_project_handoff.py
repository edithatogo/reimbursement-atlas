from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

from reimburse_atlas.dashboard_review import (
    dashboard_data_fingerprint,
    dashboard_source_fingerprint,
)
from reimburse_atlas.final_handoff import (
    _action_pinning_complete,  # ruff:ignore[import-private-name]
    _external_gate_passed,  # ruff:ignore[import-private-name]
    _mbs_pair_available,  # ruff:ignore[import-private-name]
    _read_jsonl,  # ruff:ignore[import-private-name]
    _source_download_status,  # ruff:ignore[import-private-name]
    build_final_handoff_tasks,
    write_final_handoff_tasks,
)
from reimburse_atlas.github_project import build_github_project_items, write_github_project_items
from reimburse_atlas.osf_registration import registration_snapshot_sha256
from reimburse_atlas.registry import load_conductor_tracks, load_source_files
from reimburse_atlas.source_contracts import (
    build_source_contract_validations,
    validate_path_against_contract,
    write_source_contract_validations,
)
from scripts.create_github_project_items import (
    IssueDraft,
    deduplicate_issues,
    existing_issue_paths,
    render_issue,
)
from scripts.sync_github_project import (
    _run_gh,  # ruff:ignore[import-private-name] - exercise the bounded CLI retry boundary directly.
    label_names,
    load_issue_drafts,
    normalise_body,
    project_numbers,
    sync_project,
)

ROOT = Path(__file__).resolve().parents[2]


def _source_file(source_file_id: str):
    return next(record for record in load_source_files() if record.id == source_file_id)


def test_huggingface_drift_issue_uses_track_specific_acceptance() -> None:
    issue = IssueDraft(
        epic_id="PUB-001",
        epic_title="Publication and dataset release readiness",
        title="Schedule read-only Hugging Face destination metadata drift monitoring",
        status="implemented",
    )
    body = render_issue(issue)
    assert "synchronizes issue #320" in body
    assert "GitHub issue permission only" in body
    assert "- [ ] Scope is confirmed." not in body


def test_mbs_source_contract_passes_fixture() -> None:
    record = _source_file("au_mbs_20260701_imap_txt")
    fixture = ROOT / "tests" / "fixtures" / "mbs_txt" / "20260701_MBSONLINE_IMAP_fixture.TXT"
    result = validate_path_against_contract(record, fixture)
    assert result.contract_status == "pass"
    assert "item_number" in result.observed_columns
    assert "schedule_fee" in result.observed_columns


def test_source_contracts_use_reviewed_mbs_evidence_when_raw_is_absent(tmp_path: Path) -> None:
    rows = build_source_contract_validations(load_source_files(), raw_dir=tmp_path)
    assert {row.contract_status for row in rows} <= {"pass", "skipped"}
    assert sum(row.contract_status == "pass" for row in rows) == 3
    assert (
        next(row for row in rows if row.source_file_id == "au_mbs_20260701_xml").contract_status
        == "pass"
    )
    assert any(row.contract_status == "skipped" for row in rows)
    paths = write_source_contract_validations(rows, output_dir=tmp_path / "contracts")
    assert all(path.exists() for path in paths)


def test_source_contracts_use_local_raw_file_when_present(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw_live"
    target_dir = raw_dir / "au_mbs"
    target_dir.mkdir(parents=True)
    shutil.copy2(
        ROOT / "tests" / "fixtures" / "mbs_txt" / "20260701_MBSONLINE_IMAP_fixture.TXT",
        target_dir / "20260701_MBSONLINE_IMAP.TXT",
    )
    rows = build_source_contract_validations(load_source_files(), raw_dir=raw_dir)
    row = next(item for item in rows if item.source_file_id == "au_mbs_20260701_imap_txt")
    assert row.contract_status == "pass"


def test_historical_mbs_landing_pages_are_manual_review_skips(tmp_path: Path) -> None:
    rows = build_source_contract_validations(load_source_files(), raw_dir=tmp_path)
    historical = {
        "au_mbs_2010_2019_downloads_page",
        "au_mbs_1989_2010_previous_downloads_page",
    }
    observed = {row.source_file_id: row.contract_status for row in rows}
    assert all(observed[source_file_id] == "skipped" for source_file_id in historical)


def test_github_project_export_covers_generated_issues(tmp_path: Path) -> None:
    rows = build_github_project_items(load_conductor_tracks())
    assert len(rows) >= 100
    assert any(row.item_type == "track" for row in rows)
    assert any(row.item_type == "issue" for row in rows)
    assert any(row.project_view == "Sources & ingestion" for row in rows)
    assert all(row.track_id is not None for row in rows if row.item_type == "issue")
    canonical = next(
        row for row in rows if row.title == "Use one canonical evidence-release readiness model"
    )
    assert canonical.track_id == "canonical_evidence_readiness_20260826"
    paths = write_github_project_items(rows, output_dir=tmp_path / "project")
    assert all(path.exists() for path in paths)


def test_dataset_candidate_metadata_onboarding_is_explicitly_implemented() -> None:
    from scripts.create_github_project_items import generated_track_issues

    candidates = [
        issue for issue in generated_track_issues(ROOT) if issue.epic_id == "DATASET-CANDIDATES"
    ]
    assert candidates
    assert all(issue.status == "implemented" for issue in candidates)
    assert all("status:implemented" in issue.labels for issue in candidates)


def test_generated_issue_renders_parent_subissue_link() -> None:
    rendered = render_issue(
        IssueDraft(
            epic_id="TRACK_PUBLIC_PRODUCT_CITATION_DASHBOARD",
            epic_title="Public product, citation and dashboard maturity",
            title="Validate citation metadata",
            parent_issue="Public product, citation and dashboard maturity",
        )
    )
    assert "Parent issue: Public product, citation and dashboard maturity" in rendered


def test_backlog_acceptance_criteria_are_preserved_in_generated_issue() -> None:
    """Track-specific backlog criteria must not degrade to generic placeholders."""
    from scripts.create_github_project_items import parse_backlog

    issue = next(
        item
        for item in parse_backlog()
        if item.title == "Complete OSF Preregistration metadata and protocol sections"
    )
    rendered = render_issue(issue)
    assert "Title, description, contributors, licence, subjects and tags are complete." in rendered
    assert "Refine the acceptance criteria" not in rendered


def test_generated_roadmap_issue_preserves_implementation_status() -> None:
    """Roadmap status must be visible in drafts and Project imports."""
    from scripts.create_github_project_items import generated_track_issues

    issues = generated_track_issues(ROOT)
    issue = next(
        item
        for item in issues
        if item.title == "Add dashboard provenance and mapping-evidence drill-down"
    )
    assert issue.status == "implemented"
    assert "status:implemented" in issue.labels
    assert "Status: `implemented`" in render_issue(issue)


def test_generated_output_plan_preserves_implemented_status_and_external_gate() -> None:
    """Historical local outputs stay implemented without implying publication."""
    from scripts.create_github_project_items import generated_track_issues

    issues = generated_track_issues(ROOT)
    issue = next(
        item for item in issues if item.title == "Implement output plan: out_osf_protocol_pack"
    )
    rendered = render_issue(issue)
    assert issue.status == "implemented"
    assert "status:implemented" in issue.labels
    assert "Status: `implemented`" in rendered
    assert "human or external publication gate" in rendered
    assert "- [x]" in rendered


def test_public_product_output_plans_reflect_local_implementation() -> None:
    """Public product outputs must not remain planned after their local gates pass."""
    from scripts.create_github_project_items import generated_track_issues

    issues = generated_track_issues(ROOT)
    expected = {
        "Implement output plan: out_citation_cff",
        "Implement output plan: out_public_dashboard",
        "Implement output plan: out_public_status_manifest",
    }
    observed = {issue.title: issue for issue in issues if issue.title in expected}
    assert set(observed) == expected
    assert all(issue.status == "implemented" for issue in observed.values())
    assert all("status:implemented" in issue.labels for issue in observed.values())
    assert all(
        "separate human or external publication gate remains fail-closed" in render_issue(issue)
        for issue in observed.values()
    )


def test_hugging_face_output_plans_reflect_local_workflow_implementation() -> None:
    """HF publication tooling is implemented even while remote publication is gated."""
    from scripts.create_github_project_items import generated_track_issues

    expected = {
        "Implement output plan: out_hf_dataset",
        "Implement output plan: out_hf_space",
    }
    observed = {
        issue.title: issue for issue in generated_track_issues(ROOT) if issue.title in expected
    }
    assert set(observed) == expected
    assert all(issue.status == "implemented" for issue in observed.values())
    assert all(
        "separate human or external publication gate remains fail-closed" in render_issue(issue)
        for issue in observed.values()
    )


def test_zenodo_metadata_output_is_implemented_without_doi_promotion() -> None:
    """Local Zenodo metadata must not be conflated with DOI deposition."""
    from scripts.create_github_project_items import generated_track_issues

    issues = generated_track_issues(ROOT)
    metadata = next(issue for issue in issues if issue.title == "Implement output plan: out_zenodo")
    doi = next(
        issue for issue in issues if issue.title == "Implement output plan: out_zenodo_release_doi"
    )
    assert metadata.status == "implemented"
    assert "status:implemented" in metadata.labels
    assert doi.status == "planned"
    assert "status:planned" in doi.labels


def test_research_question_issue_closes_bounded_report_without_paper_approval() -> None:
    """Evidence-ready bounded reports must not imply manuscript approval."""
    from scripts.create_github_project_items import generated_track_issues

    issue = next(
        item
        for item in generated_track_issues(ROOT)
        if item.title == "Complete protocol and report: rq_genomics_coverage_price"
    )
    rendered = render_issue(issue)
    assert issue.status == "implemented"
    assert "status:implemented" in issue.labels
    assert "type:osf" not in issue.labels
    assert issue.protocol_path == "protocols/genomics_pathology_protocol.md"
    assert issue.report_path == "reports/genomics_pathology_report.md"
    assert "`protocols/genomics_pathology_protocol.md`" in rendered
    assert "`reports/genomics_pathology_report.md`" in rendered
    assert "accountable scoped approval" in rendered
    assert "broad research-publication approval remain" in rendered
    assert "- [ ]" not in rendered


def test_implemented_roadmap_issue_does_not_render_placeholder_checklist() -> None:
    """Implemented roadmap rows must not look unstarted in GitHub."""
    rendered = render_issue(
        IssueDraft(
            epic_id="TRACK_PUBLIC_PRODUCT_CITATION_DASHBOARD",
            epic_title="Public product, citation and dashboard maturity",
            title="Correct and schema-validate CITATION.cff",
            status="implemented",
        )
    )
    assert "Status: `implemented`" in rendered
    assert "- [ ]" not in rendered
    assert "does not grant external publication or evidence approval" in rendered


def test_project_status_preserves_implemented_licence_gated_controls() -> None:
    """A licence-risk or source-review label must not hide completed bounded work."""
    from reimburse_atlas.github_project import build_github_project_items
    from reimburse_atlas.registry import load_conductor_tracks

    rows = build_github_project_items(load_conductor_tracks())
    checklist = next(
        row
        for row in rows
        if row.title == "Add URL/licence verification checklist for first-wave sources"
    )
    assert checklist.status == "done"
    reviewed_pbs = next(
        row
        for row in rows
        if row.title == "Validate PBS API CSV parser against a reviewed monthly public extract"
    )
    assert reviewed_pbs.status == "done"


def test_project_sync_reads_issue_rows_and_project_numbers(tmp_path: Path) -> None:
    """The synchronizer has a typed, duplicate-aware read model."""
    export = tmp_path / "items.jsonl"
    export.write_text(
        json.dumps({"item_type": "issue", "title": "One", "body_path": "one.md"})
        + "\n"
        + json.dumps({"item_type": "track", "title": "Track"})
        + "\n",
        encoding="utf-8",
    )
    assert [row["title"] for row in load_issue_drafts(export)] == ["One"]
    assert project_numbers({
        "items": [{"content": {"number": 326}}, {"content": {"number": 18}}]
    }) == {
        "326",
        "18",
    }
    assert label_names([{"name": "type:automation"}, {"name": ""}]) == {"type:automation"}


def test_project_sync_body_comparison_ignores_github_final_newline() -> None:
    """Generated body reconciliation must not churn on GitHub newline normalisation."""
    assert normalise_body("body\n") == normalise_body("body")
    assert normalise_body("body\n") != normalise_body("different\n")


def test_project_sync_retries_transient_gh_failures(monkeypatch, tmp_path: Path) -> None:
    """Transient GitHub availability failures get bounded retries."""
    attempts = 0

    def fake_run(*args, **kwargs):
        nonlocal attempts
        del args, kwargs
        attempts += 1
        if attempts == 1:
            return SimpleNamespace(returncode=1, stderr="HTTP 504 Gateway Timeout", stdout="")
        return SimpleNamespace(returncode=0, stderr="", stdout='{"ok": true}')

    monkeypatch.setattr("scripts.sync_github_project.shutil.which", lambda _: "/usr/bin/gh")
    monkeypatch.setattr("scripts.sync_github_project.subprocess.run", fake_run)
    monkeypatch.setattr("scripts.sync_github_project.time", SimpleNamespace(sleep=lambda _: None))

    assert _run_gh(["api", "status"], root=tmp_path) == {"ok": True}
    assert attempts == 2


def test_project_sync_dry_run_reports_body_drift(monkeypatch, tmp_path: Path) -> None:
    """Dry-run sync reports body drift without invoking a write command."""
    export_dir = tmp_path / "data" / "derived" / "github_project"
    export_dir.mkdir(parents=True)
    (export_dir / "github_project_items.jsonl").write_text(
        json.dumps({
            "item_type": "issue",
            "title": "One",
            "body_path": "generated/one.md",
        })
        + "\n",
        encoding="utf-8",
    )
    body_path = tmp_path / "generated" / "one.md"
    body_path.parent.mkdir()
    body_path.write_text("new body\n", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_gh(args: list[str], *, root: Path):
        del root
        calls.append(args)
        if args[:2] == ["issue", "list"]:
            return [{"title": "One", "number": 7, "url": "https://example/7", "body": "old"}]
        if args[:2] == ["project", "item-list"]:
            return {"items": []}
        raise AssertionError from None

    monkeypatch.setattr("scripts.sync_github_project._run_gh", fake_gh)
    actions = sync_project(
        root=tmp_path,
        repository="owner/repo",
        owner="owner",
        project_number=18,
        title_filters=("One",),
        apply=False,
    )

    assert {action["action"] for action in actions} == {
        "update_issue_body",
        "add_project_item",
    }
    assert not any(args[:2] == ["issue", "edit"] for args in calls)


def test_generated_issue_drafts_deduplicate_backlog_and_roadmap_rows() -> None:
    issues = [
        IssueDraft(epic_id="LIVE-001", epic_title="Live", title="Same title"),
        IssueDraft(epic_id="TRACK", epic_title="Track", title="same title"),
    ]
    assert len(deduplicate_issues(issues)) == 1


def test_generated_zenodo_issue_separates_preparation_from_live_deposition() -> None:
    rendered = render_issue(
        IssueDraft(
            epic_id="TRACK_DATA_PACKAGING_STANDARDS",
            epic_title="Research-data packaging standards",
            title="Create signed release and Zenodo DOI after publication approval",
        )
    )
    assert "release-automation preparation only" in rendered
    assert "#532" in rendered
    assert "authoritative" in rendered


def test_generated_huggingface_issue_records_destination_drift_boundary() -> None:
    rendered = render_issue(
        IssueDraft(
            epic_id="PUB-001",
            epic_title="Publication and dataset release readiness",
            title="Reconcile Hugging Face destination metadata with governed publication candidate",
            status="blocked",
        )
    )
    assert "destination metadata" in rendered
    assert "write-enabled reconciliation run" in rendered
    assert "Status: `blocked`" in rendered


def test_generated_issue_paths_preserve_existing_numeric_prefixes(tmp_path: Path) -> None:
    existing = tmp_path / "042-keep-this-title.md"
    existing.write_text("old draft\n", encoding="utf-8")

    paths = existing_issue_paths(tmp_path)

    assert paths["keep-this-title"] == [existing]


def test_final_handoff_records_environment_bound_tasks(tmp_path: Path) -> None:
    rows = build_final_handoff_tasks()
    assert not any(
        row.id in {"final_pip_audit_strict", "final_action_sha_pinning"}
        and row.status == "blocked_network"
        for row in rows
    )
    hf_task = next(row for row in rows if row.id == "final_hf_dataset_space")
    assert (hf_task.status, hf_task.reason_code) in {
        ("ready_local", "publication_candidate_ready"),
        ("complete", "publication_remote_parity_verified"),
        ("blocked_secret", "hf_write_credential_rejected"),
    }
    dashboard_task = next(row for row in rows if row.id == "final_dashboard_visual_review")
    mapping_task = next(row for row in rows if row.id == "final_mapping_calibration_review")
    assert (dashboard_task.status, dashboard_task.reason_code) in {
        ("complete", "dashboard_human_review_approved"),
        ("blocked_review", "dashboard_human_review_pending"),
        ("partial", "dashboard_automated_evidence_refresh_required"),
    }
    assert mapping_task.status == "complete"
    assert all(
        row.reason_code.endswith(("_pending", "_review_pending"))
        or row.reason_code == "osf_registration_fingerprint_drift"
        for row in rows
        if row.status == "blocked_review"
    )
    cms_task = next(row for row in rows if row.id == "final_cms_clfs_licence_review")
    assert (cms_task.status, cms_task.reason_code) in {
        ("complete", "checksum_bound_scope_approved"),
        ("blocked_review", "source_scope_review_pending"),
    }
    assert cms_task.review_record == "data/licence_review/decisions.jsonl"
    assert all(row.reason_code != "unspecified" for row in rows)
    assert all(row.gate_evidence for row in rows)
    assert any("reviewed-mbs-txt-pair-bundle" in row.command for row in rows)
    source_task = next(row for row in rows if row.id == "final_source_downloads")
    assert source_task.status == "partial"
    assert source_task.conductor_track == "track_live_source_ingestion"
    assert source_task.github_issues == (23, 25, 255)
    assert all(row.conductor_track.startswith("track_") for row in rows)
    assert all(row.github_issues for row in rows)
    mbs_task = next(row for row in rows if row.id == "final_mbs_pair_bundle")
    assert mbs_task.status == "complete"
    paths = write_final_handoff_tasks(rows, output_dir=tmp_path / "handoff")
    assert all(path.exists() for path in paths)


def test_final_handoff_helpers_fail_closed_and_classify_acquisition(tmp_path: Path) -> None:
    jsonl = tmp_path / "rows.jsonl"
    assert _read_jsonl(jsonl) == []
    jsonl.write_text('\n{"id": "one"}\n', encoding="utf-8")
    assert _read_jsonl(jsonl) == [{"id": "one"}]
    jsonl.write_text("{invalid}\n", encoding="utf-8")
    assert _read_jsonl(jsonl) == []
    jsonl.write_text("[]\n", encoding="utf-8")
    assert _read_jsonl(jsonl) == []

    assert _mbs_pair_available(tmp_path) is False
    raw = tmp_path / "data/raw_live/au_mbs"
    raw.mkdir(parents=True)
    (raw / "20260701_MBSONLINE_IMAP.TXT").write_text("", encoding="utf-8")
    (raw / "20260701_MBSONLINE_DESC.TXT").write_text("", encoding="utf-8")
    assert _mbs_pair_available(tmp_path) is True

    assert _action_pinning_complete(tmp_path) is False
    pin_plan = tmp_path / "data/derived/repo_automation/action_sha_pin_plan.csv"
    pin_plan.parent.mkdir(parents=True)
    pin_plan.write_text("workflow,action\n", encoding="utf-8")
    assert _action_pinning_complete(tmp_path) is True

    downloads = tmp_path / "data/derived/source_downloads"
    downloads.mkdir(parents=True)
    (downloads / "download_plans.jsonl").write_text(
        json.dumps({
            "source_file_id": "source",
            "target_path": "data/raw_live/source.csv",
            "should_execute": True,
        })
        + "\n",
        encoding="utf-8",
    )
    attempts = downloads / "download_attempts.jsonl"
    attempts.write_text(
        json.dumps({
            "source_file_id": "source",
            "target_path": "data/raw_live/source.csv",
            "status": "downloaded",
        })
        + "\n",
        encoding="utf-8",
    )
    assert _source_download_status(tmp_path) == "complete"
    attempts.write_text(
        json.dumps({
            "source_file_id": "other",
            "target_path": "data/raw_live/other.csv",
            "status": "downloaded",
        })
        + "\n",
        encoding="utf-8",
    )
    assert _source_download_status(tmp_path) == "partial"

    external_gates = tmp_path / "data/derived/external_quality_gates.json"
    external_gates.write_text("{invalid}\n", encoding="utf-8")
    assert _external_gate_passed(tmp_path, "hosted") is False
    external_gates.write_text(
        json.dumps({"records": [{"id": "hosted", "outcome": "passed"}]}),
        encoding="utf-8",
    )
    assert _external_gate_passed(tmp_path, "hosted") is True


def test_final_handoff_review_states_transition_from_evidence(tmp_path: Path) -> None:
    commit = "a" * 40
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text(commit, encoding="utf-8")
    evidence = {
        "data/derived/release_readiness/summary.json": {
            "repository_release_ready": True,
            "research_publication_ready": True,
            "evidence_release_ready": True,
            "policy_claims_ready": True,
        },
        "data/derived/osf/registration_freeze.json": {
            "review_approved": True,
            "source_cutoff_status": "approved",
            "source_cutoff": "2026-07-19T00:00:00Z",
            "protocol_digest": "a" * 64,
            "analysis_manifest_digest": "b" * 64,
        },
        "data/osf_review/registration_decision.json": {
            "schema_version": "osf-registration-decision-v1",
            "status": "approved_for_registration",
            "protocol_digest": "a" * 64,
            "analysis_manifest_digest": "b" * 64,
            "source_cutoff": "2026-07-19T00:00:00Z",
            "reviewer": "owner",
            "reviewed_at": "2026-07-23T12:00:54Z",
        },
        "data/derived/osf/remote_registration_snapshot.json": {
            "schema_version": "osf-registration-snapshot-v1",
            "registration_id": "abc12",
            "registration_url": "https://osf.io/abc12/",
            "status": "registered",
            "submitted_at": "2026-07-23T13:00:00Z",
            "immutable": True,
            "public": True,
            "pending_registration_approval": False,
            "withdrawn": False,
            "embargoed": False,
            "remote_verified_at": "2026-07-23T13:05:00Z",
            "receipt_sha256": "e" * 64,
            "protocol_digest": "a" * 64,
            "analysis_manifest_digest": "b" * 64,
            "source_cutoff": "2026-07-19T00:00:00Z",
        },
        "data/derived/mapping_study/evaluation_summary.json": {
            "status": "accepted",
            "evaluated_once": True,
        },
        "data/derived/historical_sources/summary.json": {
            "review_queue_status": "approved",
            "status": "derived_processing_approved",
        },
        "data/derived/dashboard_review/human_review.json": {
            "status": "approved_within_scope",
            "reviewed_at": "2026-07-22T00:00:00Z",
            "reviewer": "accountable-owner",
            "commit": commit,
            "automated_packet_sha256": "",
            "owner_packet_sha256": "",
            "scope": {
                "provenance": True,
                "routes": ["/"],
                "browsers": ["Chromium"],
                "operating_systems": ["macOS"],
                "assistive_technology": ["VoiceOver"],
            },
        },
        "data/derived/dashboard_review/automated_review_packet.json": {
            "status": "pass",
            "tested_commit": commit,
            "source_fingerprint": "",
            "screenshot_count": 44,
            "coverage_complete": True,
            "routes": [
                "/",
                "/analyses/",
                "/analyses/cognitive_vs_procedural_ratio/",
                "/automation/",
                "/crosswalks/",
                "/demonstrators/",
                "/ontologies/",
                "/readiness/",
                "/roadmap/",
                "/sources/",
                "/sources/au_mbs/",
            ],
            "projects": [
                "desktop-chromium",
                "mobile-chromium",
                "desktop-firefox",
                "desktop-webkit",
            ],
            "workflow": {
                "workflow": "Dashboard browser matrix",
                "run_id": "123",
                "run_attempt": "1",
                "artifact_name": "dashboard-browser-review-123",
                "workflow_url": "https://github.com/owner/repo/actions/runs/123",
            },
        },
        "data/derived/dashboard_review/owner_review_packet.json": {
            "tested_commit": commit,
            "current_head": commit,
            "commit_parity": True,
            "source_fingerprint": "",
            "provenance_assertions": [{"status": "pass"}],
            "prohibited_content_check": {"status": "pass"},
        },
    }
    for relative, payload in evidence.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")
    human_path = tmp_path / "data/derived/dashboard_review/human_review.json"
    human = json.loads(human_path.read_text(encoding="utf-8"))
    automated_path = tmp_path / "data/derived/dashboard_review/automated_review_packet.json"
    owner_path = tmp_path / "data/derived/dashboard_review/owner_review_packet.json"
    source_fingerprint = dashboard_source_fingerprint(tmp_path)
    automated_payload = json.loads(automated_path.read_text(encoding="utf-8"))
    automated_payload["source_fingerprint"] = source_fingerprint
    data_fingerprint = dashboard_data_fingerprint(tmp_path)
    automated_payload["data_fingerprint"] = data_fingerprint
    automated_path.write_text(json.dumps(automated_payload), encoding="utf-8")
    owner_payload = json.loads(owner_path.read_text(encoding="utf-8"))
    owner_payload["source_fingerprint"] = source_fingerprint
    owner_payload["data_fingerprint"] = data_fingerprint
    owner_path.write_text(json.dumps(owner_payload), encoding="utf-8")
    human["automated_packet_sha256"] = hashlib.sha256(automated_path.read_bytes()).hexdigest()
    human["owner_packet_sha256"] = hashlib.sha256(owner_path.read_bytes()).hexdigest()
    human_path.write_text(json.dumps(human), encoding="utf-8")
    snapshot_path = tmp_path / "data/derived/osf/remote_registration_snapshot.json"
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    snapshot["snapshot_sha256"] = registration_snapshot_sha256(snapshot)
    snapshot_path.write_text(json.dumps(snapshot), encoding="utf-8")
    rows = {row.id: row for row in build_final_handoff_tasks(tmp_path)}

    assert rows["final_hf_dataset_space"].status == "ready_local"
    assert "final_osf_protocol_pack" not in rows
    assert "final_osf_registration_drift_check" not in rows
    assert rows["final_mapping_calibration_review"].status == "complete"
    assert "do not reevaluate" in rows["final_mapping_calibration_review"].recommended_action
    assert rows["final_historical_source_expansion"].status == "complete"
    assert "1,048 PBS PDFs" in rows["final_historical_source_expansion"].recommended_action
    assert (
        "655 structured PBS packages"
        in rows["final_historical_source_expansion"].recommended_action
    )
    assert (
        "missing acquisition of the verified corpus"
        in rows["final_historical_source_expansion"].recommended_action
    )
    assert "December 1987" in rows["final_historical_source_expansion"].unblock_condition
    assert rows["final_dashboard_visual_review"].status == "complete"
    assert rows["final_release_candidate"].status == "ready_local"

    (tmp_path / "data/derived/zenodo").mkdir(parents=True, exist_ok=True)
    (tmp_path / "data/derived/zenodo/external_state.json").write_text(
        json.dumps({"status": "published", "release_commit": commit}), encoding="utf-8"
    )
    rows = {row.id: row for row in build_final_handoff_tasks(tmp_path)}
    assert rows["final_release_candidate"].status == "complete"
    assert rows["final_release_candidate"].external_state == "published"
    assert rows["final_zenodo_draft"].external_state == "published"
    assert rows["final_zenodo_draft"].command.endswith("--help")
    assert "Recover the existing deposition ID" in rows["final_zenodo_draft"].recommended_action


def test_published_huggingface_handoff_does_not_request_republication(tmp_path: Path) -> None:
    publication = tmp_path / "data/derived/publication"
    publication.mkdir(parents=True, exist_ok=True)
    (publication / "huggingface_remote_receipt.json").write_text(
        json.dumps({"status": "published", "remote_parity_verified": True}), encoding="utf-8"
    )
    rows = {row.id: row for row in build_final_handoff_tasks(tmp_path)}
    assert rows["final_hf_dataset_space"].status == "complete"
    assert rows["final_hf_dataset_space"].command == "gh workflow run huggingface-destination.yml"
    assert "do not republish" in rows["final_hf_dataset_space"].recommended_action


def test_mbs_descriptor_contract_passes_fixture() -> None:
    record = _source_file("au_mbs_20260701_desc_txt")
    fixture = ROOT / "tests" / "fixtures" / "mbs_txt" / "20260701_MBSONLINE_DESC_fixture.TXT"
    result = validate_path_against_contract(record, fixture)
    assert result.contract_status == "pass"
    assert result.observed_columns == ("item_number", "descriptor")


def test_pbs_contract_passes_fixture() -> None:
    record = _source_file("au_pbs_api_v3_documentation")
    fixture = ROOT / "tests" / "fixtures" / "pbs_fixture.csv"
    result = validate_path_against_contract(record, fixture)
    assert result.contract_status == "pass"
    assert "pbs_item_code" in result.observed_columns


def test_pbs_sources_use_current_authoritative_guidance() -> None:
    api_record = _source_file("au_pbs_api_v3_documentation")
    fallback_record = _source_file("au_pbs_api_csv_download_page")

    assert str(api_record.source_url) == "https://data-api.health.gov.au/pbs/api/v3/schedules"
    assert api_record.auth_env_var == "PBS_API_SUBSCRIPTION_KEY"
    assert str(fallback_record.source_url) == "https://data.pbs.gov.au/api/pbs-api.html"
    assert fallback_record.acquisition_mode == "landing_page_review"
    assert "official Publications Archive" in fallback_record.current_observation
    assert "structured-extract packages" in fallback_record.current_observation


def test_contract_detects_html_download(tmp_path: Path) -> None:
    record = _source_file("au_mbs_20260701_imap_txt")
    path = tmp_path / "20260701_MBSONLINE_IMAP.TXT"
    path.write_text("<html><head><title>not data</title></head></html>", encoding="utf-8")
    result = validate_path_against_contract(record, path)
    assert result.contract_status == "fail"
    assert any("HTML" in issue or "html" in issue for issue in result.issues)


def test_contract_detects_empty_file(tmp_path: Path) -> None:
    record = _source_file("au_mbs_20260701_desc_txt")
    path = tmp_path / "empty.TXT"
    path.write_text("", encoding="utf-8")
    result = validate_path_against_contract(record, path)
    assert result.contract_status == "fail"
    assert "empty" in result.issues[0]


def test_zip_contract_handles_valid_and_invalid_archives(tmp_path: Path) -> None:
    import zipfile

    record = _source_file("us_cms_clfs_26clabq3_ama_zip")
    valid_zip = tmp_path / "26clabq3.zip"
    with zipfile.ZipFile(valid_zip, "w") as archive:
        archive.writestr("clfs.csv", "hcpcs,payment_rate\nG0001,1.23\n")
    valid = validate_path_against_contract(record, valid_zip)
    assert valid.contract_status == "pass"
    assert "clfs.csv" in valid.observed_markers

    invalid_zip = tmp_path / "invalid.zip"
    invalid_zip.write_text("not a zip", encoding="utf-8")
    invalid = validate_path_against_contract(record, invalid_zip)
    assert invalid.contract_status == "fail"


def test_github_project_export_handles_empty_issue_dir(tmp_path: Path) -> None:
    rows = build_github_project_items(load_conductor_tracks(), generated_issue_dir=tmp_path)
    assert rows
    assert all(row.item_type == "track" for row in rows)
