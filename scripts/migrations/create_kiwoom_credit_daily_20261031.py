from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[2]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

DDL = """
CREATE TABLE IF NOT EXISTS kiwoom_credit_daily_v2 (
    stock_code TEXT NOT NULL,
    trade_date DATE NOT NULL,
    credit_balance_qty NUMERIC,
    credit_balance_amt NUMERIC,
    credit_ratio NUMERIC,
    new_credit_qty NUMERIC,
    repay_credit_qty NUMERIC,
    raw_path TEXT NOT NULL,
    run_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (stock_code, trade_date)
);
""".strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref", default=None)
    args = parser.parse_args()
    if args.apply:
        if args.approval_ref != "user_approved_20261031_kiwoom_daily4":
            raise SystemExit("refusing live DDL: approval ref is required")
        from db_compat import connect_primary_db
        conn = connect_primary_db(timeout=120)
        try:
            conn.execute(DDL)
            conn.commit()
        finally:
            conn.close()
        print({"applied": True, "table": "kiwoom_credit_daily_v2", "approval_ref": args.approval_ref})
        return 0
    print({"dry_run": True, "table": "kiwoom_credit_daily_v2", "ddl": DDL})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
