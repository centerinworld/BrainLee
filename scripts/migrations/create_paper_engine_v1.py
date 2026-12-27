"""Create the isolated PostgreSQL schema for paper-engine v1.

Dry-run is the default.  ``--apply`` creates only paper_engine_v1_* objects;
it never reads or modifies the legacy virtual/paper ledgers.
"""
from __future__ import annotations

import argparse

from db_compat import connect_primary_db


DDL = [
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_accounts (
        account_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        strategy_key TEXT NOT NULL,
        mode TEXT NOT NULL CHECK (mode IN ('verification','live')),
        config_fingerprint TEXT NOT NULL,
        engine_version TEXT NOT NULL,
        cost_model_version TEXT NOT NULL,
        initial_cash NUMERIC(20,2) NOT NULL CHECK (initial_cash > 0),
        strategy_config_json JSONB NOT NULL,
        live_start_date DATE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK ((mode = 'live' AND live_start_date IS NOT NULL) OR
               (mode = 'verification' AND live_start_date IS NULL)),
        UNIQUE (strategy_key, mode, config_fingerprint, engine_version)
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_runs (
        run_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        mode TEXT NOT NULL CHECK (mode IN ('verification','live')),
        as_of_date DATE NOT NULL,
        next_trade_date DATE,
        input_fingerprint TEXT NOT NULL,
        engine_version TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (account_id, as_of_date, engine_version)
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_run_events (
        event_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        run_id BIGINT NOT NULL REFERENCES paper_engine_v1_runs(run_id),
        event_type TEXT NOT NULL CHECK (event_type IN ('RUN_STARTED','RUN_SUCCEEDED','RUN_FAILED')),
        detail_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_signals (
        signal_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        run_id BIGINT NOT NULL REFERENCES paper_engine_v1_runs(run_id),
        stock_code TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('BUY','SELL')),
        rank_no INTEGER,
        score NUMERIC(20,8),
        evidence_json JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (run_id, stock_code, side)
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_orders (
        order_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        signal_id BIGINT NOT NULL UNIQUE REFERENCES paper_engine_v1_signals(signal_id),
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        execute_date DATE NOT NULL,
        stock_code TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('BUY','SELL')),
        quantity INTEGER NOT NULL CHECK (quantity >= 0),
        status TEXT NOT NULL CHECK (status IN ('FILLED','SKIPPED','REJECTED')),
        skip_reason TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_fills (
        fill_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        order_id BIGINT NOT NULL UNIQUE REFERENCES paper_engine_v1_orders(order_id),
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        stock_code TEXT NOT NULL,
        side TEXT NOT NULL CHECK (side IN ('BUY','SELL')),
        execute_date DATE NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity > 0),
        open_price NUMERIC(20,6) NOT NULL CHECK (open_price > 0),
        fill_price NUMERIC(20,6) NOT NULL CHECK (fill_price > 0),
        gross_amount NUMERIC(20,2) NOT NULL,
        fee_amount NUMERIC(20,2) NOT NULL DEFAULT 0,
        tax_amount NUMERIC(20,2) NOT NULL DEFAULT 0,
        slippage_amount NUMERIC(20,2) NOT NULL DEFAULT 0,
        cash_delta NUMERIC(20,2) NOT NULL,
        position_before_qty INTEGER NOT NULL CHECK (position_before_qty >= 0),
        position_after_qty INTEGER NOT NULL CHECK (position_after_qty >= 0),
        strategy_reason TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_cash_ledger (
        ledger_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        fill_id BIGINT NOT NULL UNIQUE REFERENCES paper_engine_v1_fills(fill_id),
        cash_delta NUMERIC(20,2) NOT NULL,
        balance_after NUMERIC(20,2) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_position_snapshots (
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        trade_date DATE NOT NULL,
        stock_code TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity >= 0),
        entry_date DATE NOT NULL,
        entry_price NUMERIC(20,6) NOT NULL,
        highest_price NUMERIC(20,6) NOT NULL,
        hold_days INTEGER NOT NULL CHECK (hold_days >= 0),
        corp_action_factor NUMERIC(20,8) NOT NULL DEFAULT 1,
        source_fill_id BIGINT REFERENCES paper_engine_v1_fills(fill_id),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (account_id, trade_date, stock_code)
    )""",
    """CREATE TABLE IF NOT EXISTS paper_engine_v1_equity_daily (
        account_id BIGINT NOT NULL REFERENCES paper_engine_v1_accounts(account_id),
        trade_date DATE NOT NULL,
        cash NUMERIC(20,2) NOT NULL,
        positions_value NUMERIC(20,2) NOT NULL,
        equity NUMERIC(20,2) NOT NULL,
        return_pct NUMERIC(20,8) NOT NULL,
        input_fingerprint TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (account_id, trade_date)
    )""",
    """CREATE OR REPLACE FUNCTION paper_engine_v1_reject_mutation()
    RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'paper_engine_v1 append-only relation: % is not allowed on %', TG_OP, TG_TABLE_NAME;
    END $$""",
]

APPEND_ONLY = (
    "paper_engine_v1_accounts", "paper_engine_v1_runs", "paper_engine_v1_run_events",
    "paper_engine_v1_signals", "paper_engine_v1_orders", "paper_engine_v1_fills",
    "paper_engine_v1_cash_ledger", "paper_engine_v1_position_snapshots",
    "paper_engine_v1_equity_daily",
)


def trigger_ddl(table: str) -> list[str]:
    safe = table.replace("paper_engine_v1_", "")
    return [
        f"DROP TRIGGER IF EXISTS {safe}_reject_update_delete ON {table}",
        f"CREATE TRIGGER {safe}_reject_update_delete BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION paper_engine_v1_reject_mutation()",
        f"DROP TRIGGER IF EXISTS {safe}_reject_truncate ON {table}",
        f"CREATE TRIGGER {safe}_reject_truncate BEFORE TRUNCATE ON {table} FOR EACH STATEMENT EXECUTE FUNCTION paper_engine_v1_reject_mutation()",
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    statements = DDL + [stmt for table in APPEND_ONLY for stmt in trigger_ddl(table)]
    if not args.apply:
        print(f"paper_engine_v1: dry-run; {len(statements)} PostgreSQL statements; no DB write")
        return 0
    conn = connect_primary_db(timeout=60)
    try:
        for statement in statements:
            conn.execute(statement)
        conn.commit()
        print(f"paper_engine_v1: applied {len(statements)} PostgreSQL statements")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
