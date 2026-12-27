#!/usr/bin/env python3
"""Read-only triage for backlog-v4 rows intentionally left at confidence 0.

This script does not restore, normalize, or delete backlog values.  Currency
classification is promoted to the stock level because one report excerpt can
omit the currency marker while adjacent reports for the same issuer contain
it explicitly.
"""
from __future__ import annotations

import argparse
import json
import sys
import re
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
# The workspace root has a legacy config.py; force runtime imports so this
# read-only audit always uses the PostgreSQL primary regardless of cwd.
if not sys.path or sys.path[0] != str(ROOT):
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from collectors.dart_backlog_collector import _extract_backlog_raw  # noqa: E402


SQL = """
SELECT stock_code, fiscal_year, fiscal_quarter, report_type,
       backlog_amount, backlog_unit, backlog_confidence,
       source_report_nm, source_rcept_no, source_excerpt, parser_version
  FROM dart_backlog_quarterly
 WHERE parser_version LIKE 'backlog_v4%'
   AND backlog_confidence = 0
 ORDER BY stock_code, fiscal_year, fiscal_quarter
"""

FOREIGN_MARKERS = ("USD", "EUR", "CNY", "JPY", "$", "U$", "외화", "달러")


def is_contract_balance_row(excerpt: str) -> bool:
    normalized = (excerpt or "").replace(" ", "")
    return "계약잔액" in normalized and "수주잔고" not in normalized and "수주총액" not in normalized


def classify(rows: list[dict]) -> list[dict]:
    # A missing marker in one excerpt must not hide a currency issue already
    # evidenced by another report from the same issuer.
    foreign_stocks = {
        row["stock_code"]
        for row in rows
        if any(marker in (row.get("source_excerpt") or "") for marker in FOREIGN_MARKERS)
    }
    result = []
    for row in rows:
        item = dict(row)
        code = row["stock_code"]
        if is_contract_balance_row(row.get("source_excerpt") or ""):
            item["triage_class"] = "contract_balance_not_order_backlog"
            item["triage_action"] = "keep_null_and_exclude_from_order_backlog"
        elif code in foreign_stocks:
            item["triage_class"] = "foreign_currency_or_mixed"
            item["triage_action"] = "hold_until_currency_policy"
        else:
            item["triage_class"] = "standard_order_table_parser_gap"
            item["triage_action"] = "parser_dry_run_only"
        metric = _extract_backlog_raw(row.get("source_excerpt") or "")
        item["parser_probe"] = {
            "amount": metric.backlog_amount,
            "unit": metric.backlog_unit,
            "amount_krw": metric.backlog_amount_krw,
            "confidence": metric.backlog_confidence,
            "source_unit_marker": _source_unit_marker(row.get("source_excerpt") or ""),
        }
        result.append(item)
    return result


def _source_unit_marker(excerpt: str) -> str | None:
    match = re.search(r"단위\s*[:：]\s*([^\s)；;,]{1,20})", excerpt)
    return match.group(1).strip() if match else None


def build_result() -> dict:
    with connect_primary_db(readonly=True, timeout=120) as conn:
        rows = [dict(row) for row in conn.execute(SQL).fetchall()]
    classified = classify(rows)
    counts: dict[str, int] = {}
    for row in classified:
        key = row["triage_class"]
        counts[key] = counts.get(key, 0) + 1
    return {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "query_scope": "parser_version LIKE 'backlog_v4%' AND backlog_confidence=0",
        "row_count": len(classified),
        "stock_count": len({row["stock_code"] for row in classified}),
        "counts": counts,
        "foreign_stocks": sorted({
            row["stock_code"] for row in classified
            if row["triage_class"] == "foreign_currency_or_mixed"
        }),
        "rows": classified,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "research_outputs/backlog_v4_confidence_zero_review_20261020.json",
    )
    args = parser.parse_args()
    result = build_result()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({
        "read_only": result["read_only"],
        "row_count": result["row_count"],
        "stock_count": result["stock_count"],
        "counts": result["counts"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
