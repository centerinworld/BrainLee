#!/usr/bin/env python3
"""Read-only reconciliation of tradable master rows vs DART status evidence."""
from __future__ import annotations
import csv, json, sys
from collections import Counter
from datetime import datetime
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402
from scripts.review.audit_price_margin_20261027 import classify_tradable_statuses  # noqa: E402

OUT_JSON = ROOT / "research_outputs/tradable_status_reconcile_20261027.json"
OUT_CSV = ROOT / "research_outputs/tradable_status_reconcile_20261027.csv"

def main() -> int:
    conn = connect_primary_db(timeout=180, readonly=True)
    try:
        rows = classify_tradable_statuses(conn)
    finally:
        conn.close()
    counts = Counter(row["status"] for row in rows)
    report = {"generated_at": datetime.now().astimezone().isoformat(), "mode": "read_only",
              "db_writes": 0, "population": len(rows), "counts": dict(sorted(counts.items())),
              "rows": rows,
              "definition": "security_master_history.is_tradable=1, KOSPI/KOSDAQ, non-ETF/ETN; 2026 DART status disclosures; latest stock_price_daily evidence",
              "caveat": "LIQUIDATION_TRADING is not automatically an explained freshness exception because official daily rows are expected during liquidation trading."}
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        fields = ["stock_code","status","official_last_date","official_last_volume","official_last_close","rcept_no","rcept_dt","report_nm","dart_url"]
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
    print(json.dumps({"json": str(OUT_JSON), "csv": str(OUT_CSV), "population": len(rows), "counts": dict(sorted(counts.items())), "db_writes": 0}, ensure_ascii=False))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
