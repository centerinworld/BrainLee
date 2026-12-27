#!/usr/bin/env python3
"""Build a read-only ROE repair plan from canonical CFS annual rows.

No database writes are performed. Candidates still require FnGuide/DART
comparison before any apply script is allowed to change financial_data.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default="research_outputs/valuation_reconciliation_20261018")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    out_dir = ROOT / args.output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    conn = connect_primary_db(readonly=True, timeout=120)
    try:
        limit = f"LIMIT {int(args.limit)}" if args.limit > 0 else ""
        rows = conn.execute(
            f"""
            WITH ranked AS (
                SELECT c.*,
                       ROW_NUMBER() OVER (
                         PARTITION BY c.stock_code, c.year
                         ORDER BY CASE WHEN c.quarter = 0 THEN 0 ELSE 1 END,
                                  c.updated_at DESC NULLS LAST, c.id DESC
                       ) AS rn
                FROM canonical_financial_data c
                WHERE c.is_annual = 1
                  AND c.report_type = 'CFS'
                  AND c.stock_code ~ '^[0-9]{{6}}$'
                  AND c.year IS NOT NULL
            ), annual AS (
                SELECT r.*,
                       LAG(r.total_equity) OVER (
                         PARTITION BY r.stock_code
                         ORDER BY r.year
                       ) AS previous_total_equity
                FROM ranked r
                WHERE r.rn = 1
            )
            SELECT stock_code, year, quarter, id, source_row_id,
                   net_income, total_equity, previous_total_equity, roe,
                   data_source, rule_version, decision_reason,
                   CASE
                     WHEN net_income IS NULL OR total_equity IS NULL
                          OR previous_total_equity IS NULL THEN 'missing_inputs'
                     WHEN total_equity <= 0 OR previous_total_equity <= 0 THEN 'capital_not_positive'
                     WHEN roe IS NULL THEN 'stored_roe_missing'
                     WHEN ABS(roe - net_income * 100.0 /
                              NULLIF((total_equity + previous_total_equity) / 2.0, 0))
                          <= GREATEST(0.05, ABS(net_income * 100.0 /
                              NULLIF((total_equity + previous_total_equity) / 2.0, 0)) * 0.005)
                          THEN 'already_matches_average_equity'
                     ELSE 'candidate_external_verification_required'
                   END AS status,
                   net_income * 100.0 / NULLIF((total_equity + previous_total_equity) / 2.0, 0)
                     AS calculated_roe
            FROM annual
            ORDER BY stock_code, year
            {limit}
            """
        ).fetchall()
        fields = [
            "stock_code", "year", "quarter", "canonical_id", "source_row_id",
            "net_income", "total_equity", "previous_total_equity", "stored_roe",
            "calculated_roe", "data_source", "rule_version", "decision_reason", "status",
        ]
        records = []
        for r in rows:
            records.append(dict(zip(fields, [r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[13], r[9], r[10], r[11], r[12]])))

        counts = {}
        for rec in records:
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        csv_path = out_dir / f"roe_repair_plan_{ts}.csv"
        json_path = out_dir / f"roe_repair_plan_{ts}.json"
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fields)
            writer.writeheader()
            writer.writerows(records)
        payload = {
            "read_only": True,
            "formula": "parent-attributable net income / average(previous,current parent equity) * 100",
            "source_basis": "canonical_financial_data CFS annual representative row",
            "external_verification_required": True,
            "rows": len(records),
            "counts": counts,
            "output_csv": str(csv_path),
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
