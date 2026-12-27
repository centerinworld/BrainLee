"""Dry-run-first DDL for KIS market trade ticks and derived bars."""
from __future__ import annotations

import argparse
import os


DDL = """
CREATE TABLE IF NOT EXISTS kis_trade_ticks (
  stock_code TEXT NOT NULL, traded_at TIMESTAMPTZ NOT NULL, price NUMERIC NOT NULL,
  quantity NUMERIC NOT NULL, cumulative_volume NUMERIC, cumulative_value NUMERIC,
  side TEXT, market_session TEXT NOT NULL DEFAULT 'REGULAR', source TEXT NOT NULL,
  run_id TEXT NOT NULL, raw_path TEXT NOT NULL, request_status TEXT NOT NULL,
  payload_status TEXT NOT NULL, normalization_status TEXT NOT NULL,
  error_code TEXT, sequence_or_fingerprint TEXT NOT NULL, raw_sha256 TEXT,
  fingerprint TEXT NOT NULL, schema_version TEXT NOT NULL, universe_run_id TEXT,
  universe_asof DATE, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (stock_code, traded_at, price, quantity, source, sequence_or_fingerprint)
);
CREATE INDEX IF NOT EXISTS idx_kis_trade_ticks_time ON kis_trade_ticks(stock_code, traded_at);
CREATE TABLE IF NOT EXISTS kis_trade_bars (
  stock_code TEXT NOT NULL, bar_start TIMESTAMPTZ NOT NULL, interval_minutes SMALLINT NOT NULL,
  open NUMERIC NOT NULL, high NUMERIC NOT NULL, low NUMERIC NOT NULL, close NUMERIC NOT NULL,
  volume NUMERIC NOT NULL, turnover NUMERIC NOT NULL, trade_count INTEGER NOT NULL,
  vwap NUMERIC, buy_volume NUMERIC, sell_volume NUMERIC, source TEXT NOT NULL,
  run_id TEXT NOT NULL, fingerprint TEXT NOT NULL, schema_version TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (stock_code, bar_start, interval_minutes, source, schema_version)
);
CREATE TABLE IF NOT EXISTS kis_trade_collection_runs (
  run_id TEXT PRIMARY KEY, target_date DATE NOT NULL, universe_run_id TEXT,
  universe_asof DATE, requested_count INTEGER NOT NULL, complete_count INTEGER NOT NULL DEFAULT 0,
  incomplete_count INTEGER NOT NULL DEFAULT 0, retryable_failure_count INTEGER NOT NULL DEFAULT 0,
  permanent_failure_count INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS kis_trade_retry_queue (
  stock_code TEXT NOT NULL, target_date DATE NOT NULL, run_id TEXT NOT NULL,
  next_retry_at TIMESTAMPTZ NOT NULL, attempt_count INTEGER NOT NULL DEFAULT 0,
  last_error TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'pending',
  created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (stock_code, target_date, run_id)
);
""".strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        print({"dry_run": True, "tables": ["kis_trade_ticks", "kis_trade_bars", "kis_trade_collection_runs", "kis_trade_retry_queue"], "ddl": DDL})
        return 0
    if os.environ.get("KIS_TRADE_SCHEMA_APPROVAL") != "user_approved_kis_trade_ticks_schema_20261031":
        raise SystemExit("refusing live DDL: KIS_TRADE_SCHEMA_APPROVAL is required")
    from db_compat import connect_primary_db
    conn = connect_primary_db()
    try:
        for statement in DDL.split(";"):
            if statement.strip():
                conn.execute(statement)
        conn.commit()
    finally:
        conn.close()
    print({"applied": True, "tables": ["kis_trade_ticks", "kis_trade_bars", "kis_trade_collection_runs", "kis_trade_retry_queue"]})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

