# Approval supersessions — 2026-11-16

This is a documentation-only bridge for the approval ledger. It does not alter
the external approval database.

| old approval | old ref | status | superseded by | reason | evidence |
|---:|---|---|---:|---|---|
| #126 | `isbs_033790_065510_v1` | `superseded` | #127 `isbs_033790_065510_v3` | Candidate hash mismatch / missing required fields; zero cells applied. | `research_outputs/sessionAuto_audit2_20261115.md` §1, §1-2, and §4 finding F7 |

The dry-run enumerator is
`scripts/review/dryrun_approval_supersessions_20261116.py`. It is read-only,
has no database connection, and currently lists exactly this one superseded
entry.
