#!/usr/bin/env python3
"""Export the C1 pending corporate-action rows for read-only review."""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

OUT = ROOT / "research_outputs" / "price_basis_audit" / "c1_pending_corporate_action_review_20261021.csv"

def main():
    conn = connect_primary_db(timeout=120, readonly=True)
    rows = conn.execute("""
        SELECT stock_code, event_date, previous_date, previous_close, event_close,
               price_ratio, matched_event_type, matched_report_name, evidence,
               audited_at
        FROM price_jump_audit
        WHERE classification='corporate_action_pending_confirmation'
        ORDER BY stock_code, event_date
    """).fetchall()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    names = ["stock_code", "event_date", "previous_date", "previous_close", "event_close",
             "price_ratio", "matched_event_type", "matched_report_name", "evidence", "audited_at"]
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(names)
        writer.writerows(rows)
    print({"rows": len(rows), "path": str(OUT), "db_writes": 0})

if __name__ == "__main__":
    main()
