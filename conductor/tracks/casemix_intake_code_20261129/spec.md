# Casemix intake software

Tracking issue: [#880](https://github.com/edithatogo/reimbursement-atlas/issues/880).

## Purpose

Validate an untrusted metadata envelope against existing medallion contracts
without treating it as a source-rights decision or publication authorization.

## Acceptance criteria

1. Bind source/version locators, checksums, sizes, rights and timestamps consistently.
2. Reject retained payloads, arbitrary text, private paths, duplicate fields and
   unsupported claims of approved promotion.
3. Preserve input bytes when the CLI output aliases the input.
4. Verify the generic behavior with synthetic fixtures and local software checks.

This change includes no operational handoff, acquisition inventory, source-product
metadata or publication receipt. Required hosted checks remain a separate merge gate.
