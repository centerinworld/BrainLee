#!/usr/bin/env python3
"""Enrich the existing 55-row C15 diff artifact without re-parsing or DB writes."""
from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = ROOT / "research_outputs/backlog_c15_local_v3_v4_compare_20261022.json"
import sys
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402


def cause(row: dict) -> str:
    text = f"{row.get('old_excerpt', '')} {row.get('new_excerpt', '')}"
    if any(x in text for x in ("USD", "CNY", "JPY", "EUR", "달러", "위안", "외화", "환율")):
        return "foreign_currency"
    if any(x in text for x in ("단위", "억원", "천원", "백만원", "조원", "만원")):
        return "unit"
    if any(x in text for x in ("합계", "합 계", "총계", "소계", "기말공사 계약잔액")):
        return "total_row"
    if any(x in text for x in ("수주잔고", "계약잔액", "건별", "품목", "발주처")):
        return "table_selection"
    return "other"


def main() -> None:
    data = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    changes = data.get("amount_changes_gt_2pct", [])
    for row in changes:
        match = re.search(r"_(\d{14})\.zip$", str(row.get("source", "")))
        row["source_rcept_no"] = match.group(1) if match else None
    with connect_primary_db(timeout=600, readonly=True) as conn:
        db_rows = [dict(r) for r in conn.execute(
            """
            SELECT stock_code, fiscal_year, fiscal_quarter, report_type, source_rcept_no
              FROM dart_backlog_quarterly
             WHERE backlog_confidence = 0 AND parser_version NOT LIKE 'backlog_v4%'
            """
        ).fetchall()]
    by_rcept = {str(r.get("source_rcept_no")): r for r in db_rows if r.get("source_rcept_no")}
    by_stock_year = {}
    for r in db_rows:
        by_stock_year.setdefault((str(r["stock_code"]), int(r["fiscal_year"])), []).append(r)

    for row in changes:
        source_row = by_rcept.get(row.get("source_rcept_no"))
        if source_row is None:
            candidates = by_stock_year.get((str(row["stock_code"]), int(row["year"])), [])
            source_row = candidates[0] if len(candidates) == 1 else None
        row["fiscal_quarter"] = source_row.get("fiscal_quarter") if source_row else None
        row["report_type"] = source_row.get("report_type") if source_row else None
        if row["fiscal_quarter"] is None and re.search(rf"/{int(row['year'])}_\d{{14}}\.zip$", str(row.get("source", ""))):
            row["fiscal_quarter"] = 4
            row["quarter_inference"] = "annual_document_filename"
        old_amount = row.get("old_amount_krw")
        new_amount = row.get("new_amount_krw")
        row["change_ratio"] = (float(new_amount) / float(old_amount)) if old_amount not in (None, 0) else None
        row["cause"] = cause(row)
        row["source_evidence"] = {"path": row.get("source"), "excerpt": row.get("new_excerpt", "")}
        row.pop("cause_hint", None)
    counts = Counter(row["cause"] for row in changes)
    data["amount_change_cause_counts"] = dict(counts)
    data["amount_change_cause_evidence"] = {
        name: next(row for row in changes if row["cause"] == name)
        for name in sorted(counts)
    }
    data["amount_change_detail_version"] = "2026-10-22-cause-quarter-ratio-v1"
    ARTIFACT.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"amount_changes": len(changes), "cause_counts": dict(counts), "db_writes": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
