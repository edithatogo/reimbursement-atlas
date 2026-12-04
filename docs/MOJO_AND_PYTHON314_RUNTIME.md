# Mojo-first runtime and Python 3.15.1 posture

The project uses a stable-core/frontier-edge design.

- **Mojo** is the performance-kernel layer for fixed-width tokenisation, fuzzy prefiltering, vector pre-processing and future high-throughput graph construction.
- **Python 3.15.1** is the active orchestration/runtime target for CLI, API, MCP, data contracts and packaging.
- Use an explicitly selected repo-local Python 3.15.1 environment and the current locked dependencies.
- GitHub Actions is configured for Python 3.15.1; exact-head hosted and full local qualification remain separate checks.

The repo records this in `data/seed/runtime_targets.*`. Earlier Python 3.14 receipts and this document's historical filename are retained for traceability.

The first executable kernel is `mojo/fixed_width_tokenizer.mojo`. It uses
byte-range slices for fixed-width source records and asserts parity with the
two-column Python reference fixture before emitting its smoke result. The
kernel remains intentionally small until profiling demonstrates a production
bottleneck; it does not replace the auditable Python parser by default.

`mojo/fuzzy_join.mojo` adds a bounded whitespace-token Jaccard prefilter
prototype. Its output is a candidate score only and remains subject to the
Python evidence pipeline, negative controls, and human adjudication.

`data/derived/mojo/mojo_parity_report.json` records the Python reference contract,
the bounded parity workload, deterministic workload fingerprints and the official Mojo smoke result. A missing Mojo
runtime is recorded as an environment blocker; it cannot promote or invalidate
the evidence-readiness status of the data product.

`data/derived/mojo/fuzzy_prefilter_benchmark.json` records a deterministic thresholded
benchmark over the reviewed synthetic gold-standard and negative-control pairs. The current
fixture result is recall 1.0, precision 1.0 and specificity 1.0 at threshold 0.2, but the
report remains `review_required`: synthetic fixtures do not establish real-source recall and
human mapping adjudication is still required.

The fixed-width tokenizer is implemented but review-gated. Its benchmark contract records
input/output operation counts and canonical SHA-256 fingerprints, not machine-specific timing;
this makes regeneration comparable across runners without presenting a synthetic performance
claim. The fuzzy prefilter remains a prototype until the benchmark has real reviewed mappings
and gold-standard recall has been adjudicated.
