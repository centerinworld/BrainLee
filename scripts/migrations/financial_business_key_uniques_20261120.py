"""Read-only preflight for null-safe financial business-key unique indexes."""
import argparse
import json

KEY_EXPR = "stock_code, year, COALESCE(quarter, 0), is_annual, report_type"
DDL = (
    "CREATE UNIQUE INDEX CONCURRENTLY ux_financial_data_business_key_20261120 ON financial_data (stock_code, year, COALESCE(quarter, 0), is_annual, report_type)",
    "CREATE UNIQUE INDEX CONCURRENTLY ux_cash_flow_data_business_key_20261120 ON cash_flow_data (stock_code, year, COALESCE(quarter, 0), is_annual, report_type)",
)

def plan(conn):
    result = {"mode": "dry-run", "db_writes": 0, "key": KEY_EXPR, "tables": {}, "statements": DDL}
    for table in ("financial_data", "cash_flow_data"):
        rows = conn.execute(f"SELECT {KEY_EXPR}, count(*) FROM {table} GROUP BY {KEY_EXPR} HAVING count(*) > 1 ORDER BY count(*) DESC").fetchall()
        result["tables"][table] = {"blocking_groups": len(rows), "blocking_keys": [list(row) for row in rows]}
    return result

def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if args.apply:
        raise SystemExit("apply is intentionally disabled; obtain separate approval after cleanup/readback")
    from db_compat import connect_primary_db
    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        print(json.dumps(plan(conn), ensure_ascii=False, indent=2, default=str))
    finally:
        conn.close()

if __name__ == "__main__":
    main()
