#!/usr/bin/env python3
"""Read-only full-document probe for the 11 standard C15 confidence-zero rows.

The script fetches DART documents and runs the existing parser, but never writes
the ledger. It emits only candidate metadata and a short parser excerpt so a
separate reviewer can check unit and identity before any apply is considered.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db  # noqa: E402
from collectors.dart_backlog_collector import (  # noqa: E402
    _extract_backlog_raw,
    _fetch_document_with_key_rotation,
)


SQL = """
SELECT stock_code, fiscal_year, fiscal_quarter, report_type,
       source_report_nm, source_rcept_no, source_excerpt
  FROM dart_backlog_quarterly
 WHERE parser_version LIKE 'backlog_v4%'
   AND backlog_confidence = 0
 ORDER BY stock_code, fiscal_year, fiscal_quarter
"""


def _unit_marker(text: str) -> str | None:
    match = re.search(r"단위\s*[:：]\s*([^\s)；;,]{1,20})", text)
    return match.group(1).strip() if match else None


def _is_contract_balance_false_positive(excerpt: str) -> bool:
    normalized = excerpt.replace(" ", "")
    return "계약잔액" in normalized and "수주잔고" not in normalized and "수주총액" not in normalized


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=11)
    parser.add_argument("--output", type=Path,
                        default=ROOT / "research_outputs/backlog_v4_standard_conf0_probe_20261021.json")
    args = parser.parse_args()

    with connect_primary_db(readonly=True, timeout=120) as conn:
        rows = [dict(row) for row in conn.execute(SQL).fetchall()]
    rows = [row for row in rows if row["stock_code"] not in {
        "003480", "011760", "054300", "099750", "119650", "334970"
    }][:args.limit]

    results = []
    for row in rows:
        rcept_no = row.get("source_rcept_no") or ""
        text = _fetch_document_with_key_rotation(rcept_no) if rcept_no else ""
        metric = _extract_backlog_raw(text) if text else None
        contract_balance_false_positive = bool(
            metric and _is_contract_balance_false_positive(metric.source_excerpt)
        )
        action = "hold"
        action_reason = "no_high_confidence_candidate"
        if contract_balance_false_positive:
            action_reason = "contract_balance_false_positive"
        elif metric and metric.backlog_confidence >= 0.95:
            action = "review_only"
            action_reason = "high_confidence_parser_candidate_requires_identity_check"
        results.append({
            "stock_code": row["stock_code"],
            "fiscal_year": row["fiscal_year"],
            "fiscal_quarter": row["fiscal_quarter"],
            "report_type": row["report_type"],
            "source_report_nm": row["source_report_nm"],
            "source_rcept_no": rcept_no,
            "fetch_ok": bool(text),
            "document_chars": len(text),
            "document_sha256": hashlib.sha256(text.encode()).hexdigest() if text else None,
            "source_unit_marker": _unit_marker(text),
            "candidate": ({
                "amount": metric.backlog_amount,
                "unit": metric.backlog_unit,
                "amount_krw": metric.backlog_amount_krw,
                "confidence": metric.backlog_confidence,
                "excerpt": metric.source_excerpt[:500],
            } if metric else None),
            "action": action,
            "action_reason": action_reason,
        })

    result = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "db_writes": 0,
        "requested_rows": len(rows),
        "results": results,
        "apply_candidates": sum(row["action"] == "review_only" for row in results),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("read_only", "db_writes", "requested_rows", "apply_candidates")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
