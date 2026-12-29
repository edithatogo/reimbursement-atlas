"""Read-only maintenance receipt summarizer; never communicates with GitHub."""

import argparse
import hashlib
import json
from operator import itemgetter
from pathlib import Path
from typing import NotRequired, Required, TypedDict, cast


class RunEvidence(TypedDict, total=False):
    """Observed metadata for one workflow attempt."""

    repository: Required[str]
    run_id: Required[int]
    attempt: Required[int]
    workflow: Required[str]
    source_revision: str | None
    workflow_conclusion: str | None
    artifact_ids: list[int]
    candidate_artifact_id: int | None
    publish_job_conclusion: str | None
    pr_job_conclusion: str | None
    note: str


class ReceiptRow(TypedDict):
    """An evidence row that never infers receiving acceptance."""

    repository: str
    run_id: int
    attempt: int
    source_revision: str | None
    workflow: str
    workflow_conclusion: str | None
    artifact_ids: list[int]
    candidate_artifact_id: int | None
    observed_phase: str
    publish_job_conclusion: str | None
    pr_job_conclusion: str | None
    reviewed_pr: None
    receiving_commit: None
    receiving_acceptance: str
    note: str


class Counts(TypedDict):
    """Counts of observed evidence, not inferred merges."""

    observed_runs: int
    with_artifacts: int
    candidate_artifacts: int
    verified_receiving_merges: int
    receiving_status: str


class Receipt(TypedDict):
    """Deterministic summary of the input records."""

    schema_version: int
    runs: list[ReceiptRow]
    counts: Counts
    input_sha256: NotRequired[str]


class DuplicateRunError(ValueError):
    """The source contains a duplicate run and attempt identity."""


class InvalidArtifactError(ValueError):
    """An artifact identity is malformed."""


class MissingCandidateError(ValueError):
    """The candidate is not present in the run's artifacts."""


def _validate_artifact_ids(value: object) -> list[int]:
    """Validate untrusted local JSON values without assuming their annotations.

    Args:
        value: Artifact identities from a local receipt.

    Returns:
        Validated artifact identities.

    Raises:
        InvalidArtifactError: An artifact identity is malformed.
    """
    if not isinstance(value, list):
        raise InvalidArtifactError
    result: list[int] = []
    for item in cast("list[object]", value):
        if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
            raise InvalidArtifactError
        result.append(item)
    return result


def summarize(records: list[RunEvidence]) -> Receipt:
    """Count evidence, not assumptions; success is not a merged PR.

    Args:
        records: Independently collected workflow-run metadata.

    Returns:
        A summary of the observed attempts.

    Raises:
        DuplicateRunError: A run identity occurs more than once.
        MissingCandidateError: A candidate has no matching artifact.
    """
    result: list[ReceiptRow] = []
    ids: set[tuple[str, int, int]] = set()
    for record in records:
        key = (record["repository"], record["run_id"], record["attempt"])
        if key in ids:
            raise DuplicateRunError
        ids.add(key)
        artifacts = _validate_artifact_ids(record.get("artifact_ids", []))
        candidate_value = record.get("candidate_artifact_id")
        candidate = (
            None if candidate_value is None else _validate_artifact_ids([candidate_value])[0]
        )
        if candidate is not None and candidate not in artifacts:
            raise MissingCandidateError
        phase = (
            "candidate_artifact"
            if candidate is not None
            else ("report" if artifacts else "unverified")
        )
        result.append({
            "repository": key[0],
            "run_id": key[1],
            "attempt": key[2],
            "source_revision": record.get("source_revision"),
            "workflow": record["workflow"],
            "workflow_conclusion": record.get("workflow_conclusion"),
            "artifact_ids": sorted(set(artifacts)),
            "candidate_artifact_id": candidate,
            "observed_phase": phase,
            "publish_job_conclusion": record.get("publish_job_conclusion"),
            "pr_job_conclusion": record.get("pr_job_conclusion"),
            "reviewed_pr": None,
            "receiving_commit": None,
            "receiving_acceptance": "unverified",
            "note": record.get("note", ""),
        })
    result.sort(key=itemgetter("repository", "run_id", "attempt"))
    return {
        "schema_version": 1,
        "runs": result,
        "counts": {
            "observed_runs": len(result),
            "with_artifacts": sum(bool(x["artifact_ids"]) for x in result),
            "candidate_artifacts": sum(x["observed_phase"] == "candidate_artifact" for x in result),
            "verified_receiving_merges": 0,
            "receiving_status": "unverified",
        },
    }


def main() -> None:
    """Render a receipt for a local input file without any network access."""
    parser = argparse.ArgumentParser(description=__doc__)
    _ = parser.add_argument("input", type=Path)
    args = parser.parse_args()
    source = cast("Path", args.input)
    original = source.read_bytes()
    records = cast("list[RunEvidence]", json.loads(original))
    result = summarize(records)
    result["input_sha256"] = hashlib.sha256(original).hexdigest()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
