"""Migration draft for the ka10008 daily foreign-limit table.

Default mode prints the DDL only.  Applying to the live schema is intentionally
blocked unless the caller supplies the separate migration approval environment
variable; this task only requires implementation and dry-run.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[2]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))


DDL = """
CREATE TABLE IF NOT EXISTS kiwoom_foreign_limit_daily (
    stock_code TEXT NOT NULL,
    trade_date DATE NOT NULL,
    close_price NUMERIC,
    change_qty NUMERIC,
    holding_qty NUMERIC,
    holding_ratio NUMERIC,
    limit_exhaustion_rate NUMERIC,
    raw_path TEXT NOT NULL,
    run_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (stock_code, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_kiwoom_foreign_limit_daily_date
    ON kiwoom_foreign_limit_daily (trade_date);
""".strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="explicit no-write mode (the default)")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if not args.apply:
        print({"dry_run": True, "table": "kiwoom_foreign_limit_daily", "ddl": DDL})
        return 0
    if os.environ.get("KIWOOM_DAILY4_SCHEMA_APPROVAL") != "user_approved_20261031_kiwoom_daily4":
        raise SystemExit("refusing live DDL: KIWOOM_DAILY4_SCHEMA_APPROVAL is required")
    from db_compat import connect_primary_db
    conn = connect_primary_db()
    try:
        for statement in DDL.split(";"):
            if statement.strip():
                conn.execute(statement)
        conn.commit()
    finally:
        conn.close()
    print({"applied": True, "table": "kiwoom_foreign_limit_daily"})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

