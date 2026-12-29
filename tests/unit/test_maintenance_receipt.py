"""Isolated ordinary synthetic tests for maintenance receipts."""

from typing import cast

import pytest

from scripts.maintenance_receipt import (
    DuplicateRunError,
    InvalidArtifactError,
    MissingCandidateError,
    RunEvidence,
    summarize,
)


@pytest.fixture
def record() -> RunEvidence:
    """Return one successful run with a candidate but no publication."""
    return {
        "repository": "example/fixture",
        "run_id": 1,
        "attempt": 1,
        "workflow": "maintenance",
        "workflow_conclusion": "success",
        "artifact_ids": [42],
        "candidate_artifact_id": 42,
        "publish_job_conclusion": "skipped",
        "pr_job_conclusion": "skipped",
    }


def test_success_not_merge(record: RunEvidence) -> None:
    """A successful candidate cannot establish merge or review."""
    receipt = summarize([record])
    assert receipt["counts"]["candidate_artifacts"] == 1
    assert receipt["counts"]["verified_receiving_merges"] == 0
    assert receipt["runs"][0]["reviewed_pr"] is None


def test_duplicate_fails(record: RunEvidence) -> None:
    """Reject duplicate attempt identities."""
    with pytest.raises(DuplicateRunError):
        summarize([record, record])


def test_missing_candidate_fails(record: RunEvidence) -> None:
    """Reject a candidate that is absent from the artifact list."""
    changed: RunEvidence = {**record, "artifact_ids": []}
    with pytest.raises(MissingCandidateError):
        summarize([changed])


def test_order_invariant(record: RunEvidence) -> None:
    """The summary is independent of input order."""
    changed: RunEvidence = {**record, "run_id": 2}
    assert summarize([changed, record]) == summarize([record, changed])


def test_absent_is_unverified(record: RunEvidence) -> None:
    """Missing artifacts remain unverified."""
    changed: RunEvidence = {**record, "artifact_ids": [], "candidate_artifact_id": None}
    receipt = summarize([changed])
    assert receipt["runs"][0]["observed_phase"] == "unverified"


def test_malformed_artifact_fails(record: RunEvidence) -> None:
    """Reject malformed JSON values rather than trusting type annotations."""
    malformed = cast("RunEvidence", {**record, "artifact_ids": ["not-an-id"]})
    with pytest.raises(InvalidArtifactError):
        summarize([malformed])


@pytest.mark.parametrize("value", [True, False, 42.0, 0, -1])
def test_artifact_requires_positive_integer(record: RunEvidence, value: object) -> None:
    """Reject values that are not genuine positive integer IDs."""
    malformed = cast("RunEvidence", {**record, "artifact_ids": [value]})
    with pytest.raises(InvalidArtifactError):
        summarize([malformed])


@pytest.mark.parametrize("value", [True, False, 42.0, 0, -1])
def test_candidate_requires_positive_integer(record: RunEvidence, value: object) -> None:
    """Do not let Boolean or floating-point candidate IDs compare equal."""
    malformed = cast("RunEvidence", {**record, "candidate_artifact_id": value})
    with pytest.raises(InvalidArtifactError):
        summarize([malformed])


def test_optional_candidate_absent(record: RunEvidence) -> None:
    """A null candidate remains absent rather than becoming an artifact ID."""
    changed: RunEvidence = {**record, "candidate_artifact_id": None}
    receipt = summarize([changed])
    assert receipt["runs"][0]["candidate_artifact_id"] is None
    assert receipt["runs"][0]["observed_phase"] == "report"
