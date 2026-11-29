# Software validation

Executed against this software-only worktree:

- Pixi quick profile: all 17 gates passed.
- Focused synthetic intake, existing medallion and architecture tests: 58 passed
  in total, including 49 intake checks.
- Generated architecture report: no unknown layers, boundary violations or cycles.

The original Pixi environment was reused through its unchanged manifest, with
`REIMBURSE_ATLAS_ROOT` set to this worktree and `UV_NO_SYNC=1`. The quick harness
ran each gate with this worktree as its working directory and Python source path.
Pixi refused direct activation through an environment-directory symlink, so its
prefix metadata was left unchanged. Focused tests used the same environment's
Python with this worktree's `PYTHONPATH=src`.

The full CI profile was not rerun for this software-only branch. Required hosted
checks remain pending before merge. These results describe software
and synthetic fixtures; they contain no operational intake, acquired-source
inventory, product checksums or source-publication decision.
