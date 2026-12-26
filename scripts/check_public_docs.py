"""Check that public documentation matches the fail-closed release contract."""

from __future__ import annotations

import json
import os
import re
import subprocess  # nosec B404
from pathlib import Path
from typing import cast
from urllib.parse import urlparse

from reimburse_atlas.registry import project_root

REQUIRED_README_MARKERS = (
    "## Current public status",
    "CITATION.cff",
    "Apache-2.0",
    "apps/dashboard/public/status.json",
    "evidence-ready",
    "human research review",
    "docs/RELEASE_VERIFICATION.md",
)
PUBLIC_URL_MARKERS = (
    "https://github.com/edithatogo/reimbursement-atlas",
    "https://edithatogo.github.io/reimbursement-atlas/",
)
CURRENT_STATE_DOCS = (
    "docs/FINAL_HANDOFF.md",
    "docs/RELEASE_READINESS.md",
    "docs/OSF_WORKFLOW.md",
    "docs/ZENODO_RELEASE_PREPARATION.md",
    "conductor/context/CURRENT_FOCUS.md",
)
FULL_SHA_PATTERN = re.compile(r"(?<![0-9a-f])([0-9a-f]{40})(?![0-9a-f])")


def git_commit(root: Path, revision: str) -> str | None:
    """Resolve a commit reference without making the documentation gate write state."""
    # The argv is fixed and shell-free; only the revision selector varies.
    result = subprocess.run(  # nosec B603 B607
        ["git", "rev-parse", revision],
        cwd=root,
        capture_output=True,
        check=False,
        text=True,
    )
    commit = result.stdout.strip()
    return commit if result.returncode == 0 and len(commit) == 40 else None


def git_is_ancestor(root: Path, ancestor: str, descendant: str = "HEAD") -> bool:
    """Return whether a documented snapshot is in the checked-out history."""
    descendants = [descendant]
    if descendant == "HEAD":
        # Post-merge checkouts can expose the remote-tracking ref while keeping
        # the checked-out history shallow. Use it when available so documented
        # parent snapshots remain verifiable without weakening the gate.
        descendants.append("origin/main")
    for candidate in dict.fromkeys(descendants):
        result = subprocess.run(  # nosec B603 B607
            ["git", "merge-base", "--is-ancestor", ancestor, candidate],
            cwd=root,
            capture_output=True,
            check=False,
            text=True,
        )
        if result.returncode == 0:
            return True
    return False


def current_state_commits(root: Path) -> tuple[str, ...]:
    """Return commits immediately available to a PR or post-squash checkout.

    A PR cannot know its eventual squash SHA. Its base commit and first parent are
    stable, while a post-merge checkout may expose only the new merge SHA. Older
    release snapshots are checked separately for ancestry.
    """
    candidates = [
        git_commit(root, "origin/main"),
        git_commit(root, "HEAD^1"),
        git_commit(root, "HEAD"),
    ]
    return tuple(dict.fromkeys(commit for commit in candidates if commit is not None))


def is_pull_request_ci() -> bool:
    """Return whether the gate is running on a GitHub pull-request merge ref."""
    return (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("GITHUB_EVENT_NAME") == "pull_request"
    )


def validate_public_docs(root: Path) -> list[str]:  # ruff:ignore[too-many-branches] - explicit public-doc contract checks
    """Return documentation drift or overclaiming errors."""
    readme = (root / "README.md").read_text(encoding="utf-8")
    citation = (root / "CITATION.cff").read_text(encoding="utf-8")
    license_text = (root / "LICENSE").read_text(encoding="utf-8")
    notice_text = (root / "NOTICE").read_text(encoding="utf-8")
    status = json.loads((root / "apps/dashboard/public/status.json").read_text(encoding="utf-8"))
    errors = [
        f"README is missing required marker: {marker}"
        for marker in REQUIRED_README_MARKERS
        if marker not in readme
    ]
    commits = current_state_commits(root)
    if not commits:
        errors.append(
            "Unable to resolve a base, parent or checked-out commit for current-state documentation"
        )
    else:
        document_commits: set[str] = set()
        for relative in CURRENT_STATE_DOCS:
            path = root / relative
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            matches = [commit for commit in commits if commit in text]
            snapshot_matches = [
                commit
                for commit in FULL_SHA_PATTERN.findall(text)
                if commit in commits or git_is_ancestor(root, commit)
            ]
            if not matches and not is_pull_request_ci():
                if not snapshot_matches:
                    errors.append(
                        f"{relative} does not reference a valid current-state or ancestor "
                        f"release snapshot ({', '.join(commits)})"
                    )
            else:
                document_matches = matches or snapshot_matches or FULL_SHA_PATTERN.findall(text)
                if not document_matches:
                    errors.append(f"{relative} contains no full current-state commit")
                else:
                    document_commits.add(document_matches[0])
        if len(document_commits) > 1:
            errors.append(
                "Authoritative current-state documents reference different commits: "
                + ", ".join(sorted(document_commits))
            )
    if 'repository-code: "https://github.com/edithatogo/reimbursement-atlas"' not in citation:
        errors.append("CITATION.cff repository-code does not point to the public repository")
    if (
        status.get("evidence", {}).get("status") != "ready"
        and "not evidence-ready" not in readme.lower()
    ):
        errors.append("README must state that the current product is not evidence-ready")
    if status.get("publication", {}).get("status") == "gated" and "manual" not in readme.lower():
        errors.append("README must describe gated publication as manual")
    if ">=3.15.2,<3.16" not in (root / "pyproject.toml").read_text(encoding="utf-8"):
        errors.append("README runtime claim cannot be verified against pyproject.toml")
    if "Apache License" not in license_text or "Version 2.0" not in license_text:
        errors.append("LICENSE must contain the canonical Apache License, Version 2.0 text")
    if "Underlying source data" not in notice_text:
        errors.append("NOTICE must distinguish project code from underlying source data terms")
    for url in PUBLIC_URL_MARKERS:
        if url not in readme or urlparse(url).scheme != "https":
            errors.append(f"README is missing canonical HTTPS URL: {url}")
    return errors


def build_public_docs_report(root: Path) -> dict[str, object]:
    """Build a machine-readable report for the documentation freshness gate."""
    errors = validate_public_docs(root)
    return {
        "schema_version": "public-docs-v1",
        "status": "pass" if not errors else "fail",
        "error_count": len(errors),
        "errors": errors,
        "checked_files": [
            "README.md",
            "CITATION.cff",
            "LICENSE",
            "NOTICE",
            "pyproject.toml",
            "apps/dashboard/public/status.json",
            *CURRENT_STATE_DOCS,
        ],
        "canonical_urls": list(PUBLIC_URL_MARKERS),
    }


def main() -> None:
    """Fail closed when public documentation drifts from generated status."""
    root = project_root()
    report_path = root / "data" / "derived" / "repo_automation" / "public_docs_freshness.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = build_public_docs_report(root)
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    errors = cast("list[str]", report["errors"])
    if errors:
        raise SystemExit("Public documentation check failed:\n- " + "\n- ".join(errors))
    print("Public documentation check passed: README and citation claims match status gates.")


if __name__ == "__main__":
    main()
