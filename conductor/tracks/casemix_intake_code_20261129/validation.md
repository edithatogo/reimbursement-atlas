# Software validation

## Full profile and generated-summary correction

The actual Pixi CI profile executed all 27 gates against this software-only
worktree. The full test suite and its coverage requirement passed; measured line
and branch coverage was 90.35%. The final receipt records 26 passed gates and
one failed gate, `npm_audit_dashboard`. The production-dependency audit remains
blocking and has not been waived or changed.

The first full-profile attempt also returned a type-check environment error:
Basedpyright found zero code errors but could not locate the configured `.venv`
alias. After restoring the alias to the existing environment, the exact native
`basedpyright` gate was rerun successfully. The canonical 27-record receipt and
summary were then generated from those actual run records. No dependency or
software implementation changed during this environment repair.

The earlier quick-only receipt omitted five required full-profile gates. CI
regenerated release readiness from that receipt while leaving a contradictory
medallion summary. The correction retains the full-profile evidence and runs the
native medallion, release-readiness and dependent projection builders in their
canonical order. Both summaries now report evidence release as not ready; the
public status and local release plan agree. No source or publication approval is
created by regeneration.

## Verification

- Exact formerly failing test passed:
  `tests/unit/test_medallion_projection.py::test_committed_medallion_and_release_summaries_share_readiness`.
- Fresh in-memory release-readiness and public-status builders match the stored outputs.
- Research-package descriptors match fresh builders, dashboard mirrors match
  their derived inputs, and every seed-lake JSONL checksum verifies.
- The seed lake retains all configured tables and both Parquet and DuckDB outputs.
- Previous focused intake, existing medallion and architecture checks passed;
  this correction did not change their software or fixtures.

The original Pixi environment was reused through its unchanged manifest, with
`REIMBURSE_ATLAS_ROOT` targeting this worktree, `UV_PROJECT_ENVIRONMENT` selecting
the existing environment and `UV_NO_SYNC=1`. Gates executed with this worktree as
their working directory and Python source path. The seed-lake writer used one
DuckDB thread and a 256 MB memory limit; output formats were preserved.

Required hosted checks remain pending before merge. Dependency-audit remediation
remains separate work. This track contains software checks and synthetic fixtures,
not an operational source inventory, source-product admission or rights decision.
