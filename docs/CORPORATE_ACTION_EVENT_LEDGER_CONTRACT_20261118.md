# CB·BW·merger corporate-action event ledger contract (proposal)

Status: proposal only. No DDL, collection, migration, restart, or live apply is approved.

## Scope and evidence

Each economic event is append-only evidence keyed idempotently by `(rcept_no, stock_code)`; the receipt number is the immutable source identity. Store source report title, family, filing timestamp, event date, parser revision, raw-source digest, and a bounded provenance reference. A correction or withdrawal is an append-only revision/status record and never a new economic event. Revisions link to the superseded receipt and preserve prior evidence.

Event dates must come from the report's explicit effective/record date, not collection time. DART is the discovery/source record; price evidence must use point-in-time daily prices and a date-sensitive corporate-action basis, while share-count evidence must use point-in-time issued shares. No adjustment is publishable without both linkage decisions and their source timestamps.

## Integrity and operational gates

Upserts may only be idempotent inserts or revision records; duplicate `(rcept_no, stock_code)` economic keys are rejected. Every proposed write requires a pre-write fingerprint, transaction audit row, and independent readback of every field plus duplicate-key and receipt-link checks. Missing tables, ambiguous titles, absent receipt numbers, or unmatched price/share evidence fail closed as `unverifiable`.

The audit CLI is read-only and reports `db_writes=0` and `write_proposals=0`. Any future DDL, backfill, or collection requires separate written approval, an execution contract, backup/audit evidence, and post-write verification. This document grants no such approval.

DONE
