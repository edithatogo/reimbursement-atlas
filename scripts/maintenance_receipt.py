"""Read-only maintenance receipt summarizer; never communicates with GitHub."""
import argparse
import hashlib
import json
from pathlib import Path


def summarize(records):
    """Count evidence, not assumptions. A run's success is not a merged PR."""
    result = []
    ids = set()
    for record in records:
        key = (record["repository"], record["run_id"], record["attempt"])
        if key in ids:
            raise ValueError("duplicate run identity")
        ids.add(key)
        artifacts = record.get("artifact_ids", [])
        if not isinstance(artifacts, list) or not all(
            isinstance(x, int) and x > 0 for x in artifacts
        ):
            raise ValueError("invalid artifact identity")
        candidate = record.get("candidate_artifact_id")
        if candidate is not None and candidate not in artifacts:
            raise ValueError("candidate artifact missing from run evidence")
        phase = (
            "candidate_artifact"
            if candidate is not None
            else ("report" if artifacts else "unverified")
        )
        # Do not infer publication, review, merge or receiving status from the run.
        result.append(
            {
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
            }
        )
    result.sort(key=lambda row: (row["repository"], row["run_id"], row["attempt"]))
    return {
        "schema_version": 1,
        "runs": result,
        "counts": {
            "observed_runs": len(result),
            "with_artifacts": sum(bool(x["artifact_ids"]) for x in result),
            "candidate_artifacts": sum(
                x["observed_phase"] == "candidate_artifact" for x in result
            ),
            "verified_receiving_merges": 0,
            "receiving_status": "unverified",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    original = args.input.read_bytes()
    result = summarize(json.loads(original))
    result["input_sha256"] = hashlib.sha256(original).hexdigest()
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
