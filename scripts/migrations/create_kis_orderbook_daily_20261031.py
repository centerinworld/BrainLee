"""Dry-run-first migration for versioned KIS order-book snapshots."""
from __future__ import annotations

import argparse
import os


DDL = """
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS universe_run_id TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS universe_asof DATE;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS stock_type TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS market TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS observed_at_bucket TIMESTAMPTZ;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS schema_version TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS request_status TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS payload_status TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS normalization_status TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS error_code TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS raw_path TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS raw_sha256 TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS fingerprint TEXT;
ALTER TABLE orderbook_snapshots ADD COLUMN IF NOT EXISTS run_id TEXT;
CREATE UNIQUE INDEX IF NOT EXISTS uq_orderbook_snapshot_v1
  ON orderbook_snapshots(stock_code, observed_at_bucket, source, schema_version);
CREATE TABLE IF NOT EXISTS orderbook_collection_runs (
  run_id TEXT PRIMARY KEY, target_date DATE NOT NULL, universe_run_id TEXT NOT NULL,
  universe_asof DATE NOT NULL, universe_count INTEGER NOT NULL,
  complete_count INTEGER NOT NULL DEFAULT 0, incomplete_count INTEGER NOT NULL DEFAULT 0,
  retryable_failure_count INTEGER NOT NULL DEFAULT 0, permanent_failure_count INTEGER NOT NULL DEFAULT 0,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS orderbook_retry_queue (
  stock_code TEXT NOT NULL, target_date DATE NOT NULL, run_id TEXT NOT NULL,
  next_retry_at TIMESTAMPTZ NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY(stock_code, target_date, run_id)
);
""".strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    if not args.apply:
        print({'dry_run': True, 'table': 'orderbook_snapshots', 'ddl': DDL})
        return 0
    if os.environ.get('KIS_ORDERBOOK_SCHEMA_APPROVAL') != 'user_approved_kis_orderbook_schema_20261031':
        raise SystemExit('refusing live DDL: KIS_ORDERBOOK_SCHEMA_APPROVAL is required')
    from db_compat import connect_primary_db
    conn = connect_primary_db()
    try:
        for statement in DDL.split(';'):
            if statement.strip(): conn.execute(statement)
        conn.commit()
    finally:
        conn.close()
    print({'applied': True, 'table': 'orderbook_snapshots'})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
