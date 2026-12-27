#!/usr/bin/env python3
"""P3-KRX audit ledger migration.

The ledger is append-only at the database boundary: UPDATE, DELETE, and
TRUNCATE are rejected by triggers on both tables. ``run_id`` is a UUID for
execution identity, while ``(check_date, code_version)`` remains the logical
idempotency key: the same version on the same date is the same logical check
and is recorded with ``DO NOTHING``.

Dry-run is the default. Applying or rolling back the public schema still
requires an approval reference and ``P3_KRX_LIVE_APPROVED=1``.
"""
import argparse
import json
import sys
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

LIVE_APPROVAL_ENV = "P3_KRX_LIVE_APPROVED"


def require_live_approval(approval_ref, operation):
    if not (approval_ref or "").strip() or os.environ.get(LIVE_APPROVAL_ENV) != "1":
        raise PermissionError(
            f"REFUSED: {operation} requires --approval-ref and {LIVE_APPROVAL_ENV}=1"
        )

DDL = """
CREATE TABLE IF NOT EXISTS price_close_krx_check_runs (
  run_id UUID PRIMARY KEY,
  check_date DATE NOT NULL,
  compared_rows INTEGER NOT NULL CHECK (compared_rows >= 0),
  mismatch_count INTEGER NOT NULL CHECK (mismatch_count >= 0),
  max_abs_diff NUMERIC NOT NULL DEFAULT 0,
  status TEXT NOT NULL CHECK (status IN ('ok','mismatch','source_missing')),
  source_status TEXT NOT NULL CHECK (source_status IN ('available','missing')),
  code_version TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
  ,UNIQUE (check_date, code_version)
);
CREATE TABLE IF NOT EXISTS price_close_krx_check_mismatches (
  run_id UUID NOT NULL REFERENCES price_close_krx_check_runs(run_id),
  stock_code TEXT NOT NULL,
  mismatch_fields TEXT NOT NULL,
  pg_close NUMERIC,
  krx_close NUMERIC,
  abs_diff NUMERIC NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (run_id, stock_code)
);
CREATE INDEX IF NOT EXISTS idx_price_close_krx_check_mismatch_run
  ON price_close_krx_check_mismatches(run_id);

CREATE OR REPLACE FUNCTION prevent_price_close_krx_ledger_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'price_close_krx ledger is append-only: % on % is forbidden', TG_OP, TG_TABLE_NAME
    USING ERRCODE = '25006';
END;
$$;

DROP TRIGGER IF EXISTS price_close_krx_runs_no_mutation ON price_close_krx_check_runs;
CREATE TRIGGER price_close_krx_runs_no_mutation
  BEFORE UPDATE OR DELETE ON price_close_krx_check_runs
  FOR EACH ROW EXECUTE FUNCTION prevent_price_close_krx_ledger_mutation();
DROP TRIGGER IF EXISTS price_close_krx_runs_no_truncate ON price_close_krx_check_runs;
CREATE TRIGGER price_close_krx_runs_no_truncate
  BEFORE TRUNCATE ON price_close_krx_check_runs
  FOR EACH STATEMENT EXECUTE FUNCTION prevent_price_close_krx_ledger_mutation();

DROP TRIGGER IF EXISTS price_close_krx_mismatches_no_mutation ON price_close_krx_check_mismatches;
CREATE TRIGGER price_close_krx_mismatches_no_mutation
  BEFORE UPDATE OR DELETE ON price_close_krx_check_mismatches
  FOR EACH ROW EXECUTE FUNCTION prevent_price_close_krx_ledger_mutation();
DROP TRIGGER IF EXISTS price_close_krx_mismatches_no_truncate ON price_close_krx_check_mismatches;
CREATE TRIGGER price_close_krx_mismatches_no_truncate
  BEFORE TRUNCATE ON price_close_krx_check_mismatches
  FOR EACH STATEMENT EXECUTE FUNCTION prevent_price_close_krx_ledger_mutation();
""".strip()

ROLLBACK_SQL = """
DROP TRIGGER IF EXISTS price_close_krx_mismatches_no_truncate ON price_close_krx_check_mismatches;
DROP TRIGGER IF EXISTS price_close_krx_mismatches_no_mutation ON price_close_krx_check_mismatches;
DROP TRIGGER IF EXISTS price_close_krx_runs_no_truncate ON price_close_krx_check_runs;
DROP TRIGGER IF EXISTS price_close_krx_runs_no_mutation ON price_close_krx_check_runs;
DROP TABLE IF EXISTS price_close_krx_check_mismatches;
DROP TABLE IF EXISTS price_close_krx_check_runs;
DROP FUNCTION IF EXISTS prevent_price_close_krx_ledger_mutation();
""".strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--approval-ref", default="")
    ap.add_argument("--rollback", action="store_true")
    a = ap.parse_args()
    if a.apply:
        try:
            require_live_approval(a.approval_ref, "migration --apply/--rollback")
        except PermissionError as exc:
            raise SystemExit(str(exc))
    payload = {"mode": "dry-run", "ddl": DDL, "rollback_sql": ROLLBACK_SQL,
               "apply_allowed": True, "append_only_writer": "INSERT only"}
    if a.apply:
        from db_compat import connect_primary_db
        conn = connect_primary_db(timeout=60)
        try:
            sql = ROLLBACK_SQL if a.rollback else DDL
            conn.execute(sql)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        payload = {"mode": "rollback" if a.rollback else "apply", "approval_ref": a.approval_ref,
                   "tables": ["price_close_krx_check_runs", "price_close_krx_check_mismatches"]}
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
