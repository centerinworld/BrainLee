# Source-inconsistent CapEx evidence contract

`scripts/review/audit_capex_source_inconsistent_20261118.py` is a read-only
evidence checker for the 36-cell request in
`research_outputs/sessionA_source_inconsistent36_request_20261108.json`.

The checker preserves the request key exactly: stock, year, quarter, report
type (`CFS` or `OFS`), field, report code, and period basis. DART `list.json`
is report-level metadata and cannot prove which cash-flow statement supplied a
CapEx value. A correction notice is therefore recorded as evidence only and is
classified as `CORRECTION_FOUND`; it never creates a replacement value.

Classification is deterministic:

* `CORRECTION_FOUND`: an exact-period report entry contains `[기재정정]`.
* `NO_CORRECTION_FOUND`: an exact-period report entry exists without a
  correction notice. This does not resolve the source inconsistency.
* `MISSING_SOURCE`: list metadata is absent, invalid, or has no exact-period
  report entry. A missing notice is not treated as proof that no correction
  exists.

`recalculation_ready` is true only when the row is source-inconsistent, the
exact-period list entry exists without a correction notice, and every raw path
declared by the request exists. It remains a handoff signal, not an apply
candidate.

The checker must not infer CapEx from a subset sum, reconcile CFS and OFS,
change cumulative-to-quarterly signs, invent missing values, or write the
ledger. In particular, a cumulative decrease or mixed sign is evidence to
review—not a formula for a replacement value. The output explicitly records
`subset_sum_inference: false`, `apply_performed: false`, and `db_writes: 0`.

The next step is a separately approved candidate workflow that reopens the
exact DART filing, verifies the requested CFS/OFS table and period basis, and
produces a reviewed candidate. Only a separately approved apply workflow may
change the ledger; this checker is never that workflow.
