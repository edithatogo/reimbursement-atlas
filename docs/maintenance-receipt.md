# Reviewed maintenance receipts

Status: proposed; not a new authorization or automatic writer.

The maintenance workflows must distinguish *observations*, *candidate artifacts*,
*reviewed PRs*, and *accepted receiving commits*. A successful diagnostic run is
not evidence that a branch was written or a backlog item resolved. Preserve the
existing branch protections, scientific and rights gates, and owner-reviewed
receiving process. No new permission, credentials, workflow trigger, or direct
default-branch write is introduced by this document.

## Baseline (29 December 2026)

| Workflow/run | Observed artifact | Publication outcome |
| --- | --- | --- |
| [Conflict reconciliation 52411758401](https://github.com/edithatogo/reimbursement-atlas/actions/runs/52411758401) | 18098148559 | Report only |
| [Action-pin maintenance 52303419469](https://github.com/edithatogo/reimbursement-atlas/actions/runs/52303419469) | 18054700075 | PR creation skipped |
| [Local agent maintenance 52372507974](https://github.com/edithatogo/reimbursement-atlas/actions/runs/52372507974) | 18081448525 candidate; 18082616858 diagnostics | Branch and PR publishing skipped |

Artifact identity is observed metadata, not independent review of its bytes.
PR #916 merged to deed79d33cffb3555e3e8301120d2f341f4c5dd0; all 13 observed
receiving workflows passed. No causal link to the maintenance runs above was
verified. PR #917 subsequently opened, so for this isolated pair one entry and
one verified merge net to zero. Do not infer a complete repository-wide flow.

## Receipt and acceptance

Use the accompanying read-only receipt summarizer on verified non-sensitive
metadata to record run, attempt, source revision, candidate identity and
publication-job conclusions. Preserve original evidence and distinguish missing,
skipped, cancelled and failed checks from observed execution.

The authorized maintainer reviews ordinary candidate changes using existing
repository procedures. Retain explicit evidence of the reviewed PR head, actual
tested commit, receiving commit, required checks and reviewed change disposition.
Leave the receiving result unverified until that evidence is independently
checked. Do not treat a candidate artifact or an approved plan as merge credit.

For backlog measurement, track opened/reopened PRs, verified merges, closures
without merge and unknown exits separately; net change is derived from comparable
complete snapshots. Count PRs brought to verified green separately from merged
PRs. Attribute a merge to a maintenance run only with an explicit evidence chain;
otherwise label attribution unverified.

## Validation

The isolated receipt prototype passed five synthetic unit tests and produced
byte-identical output on repeated input. This proposal is not yet qualified by the
repository's full local-quality, generated-evidence convergence, or receiving
checks. Retain the existing dependency-refresh and harness-engineering tracks;
do not create a competing owner or declare the maintenance loop complete.
