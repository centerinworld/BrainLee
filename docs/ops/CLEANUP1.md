# CLEANUP1 acceptance

Purpose: remove the 38 bogus-code `financial_data` rows created by run `fa0e4c41` at `2026-11-28 23:27`.

The owner script is `scripts/ops/guardfix_cleanup_bad_codes.sh`.

Acceptance criteria:

- Default mode is a read-only dry run and prints matching ids/codes.
- Apply requires `OWNER_APPLY_TOKEN=YES-<today>` and backs up matching rows before deletion.
- Deletion is limited to the dry-run ids and requires `length(stock_code)<>6` plus the `created_at::text LIKE '2026-11-28 23:27%'` predicate.
- One `data_fix_log` row is written and readback reports zero remaining matches.
- `--rehearse` uses the same delete/log path against TEMP shadow tables, prints 38 before, 0 after, backup 38, production 38 after rollback, and never writes public tables.
- Tests cover dry-run and missing-token refusal.
