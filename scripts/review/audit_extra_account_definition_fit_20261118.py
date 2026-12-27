#!/usr/bin/env python3
"""Read-only definition-fit audit for receivables and long-term borrowings.

The audit deliberately does not call the 2026-10-05 builder: that builder
learns a receivables definition and writes ``financial_extra_accounts``.
This command compares independent evidence cell-by-cell and emits only an
audit artifact.  It never selects a winner, registers an exception, or writes
to a production table.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

REQUESTED_FIELDS = ("trade_other_receivables", "long_borrowings")
CLASSIFICATIONS = ("definition-match", "source-mismatch", "unavailable", "unresolved")


def evidence_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return False
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def classify_cell(cell: dict[str, Any]) -> dict[str, Any]:
    """Classify without producing a replacement value.

    Evidence dimensions are intentionally separate.  A value match cannot
    overcome a CFS/OFS, period, unit, definition, or duplicate-evidence issue.
    """
    evidence = cell.get("evidence") or {}
    required = ("definition", "basis", "period", "unit", "value")
    missing = [k for k in required if evidence.get(k) in (None, "")]
    if missing:
        substantive = [k for k, v in evidence.items() if k != "basis" and v not in (None, "", [])]
        status = "unavailable" if not substantive else "unresolved"
    elif evidence.get("duplicate_source_evidence"):
        status = "unresolved"
    elif any(evidence.get(f"{k}_match") is False for k in ("definition", "basis", "period", "unit")):
        status = "source-mismatch"
    elif evidence.get("definition_match") is True and evidence.get("basis_match") is True and evidence.get("period_match") is True and evidence.get("unit_match") is True and _same(evidence.get("value"), evidence.get("source_value")):
        status = "definition-match"
    else:
        status = "unresolved"
    return {
        "stock_code": str(cell.get("stock_code", "")),
        "fiscal_year": cell.get("fiscal_year"),
        "quarter": cell.get("quarter"),
        "report_type": cell.get("report_type"),
        "field": cell.get("field"),
        "classification": status,
        "source_identifiers": evidence.get("source_identifiers", []),
        "evidence_hash": evidence_hash(evidence),
        "unresolved_reasons": sorted(missing) if missing else (evidence.get("unresolved_reasons") or []),
    }


def audit_cells(cells: list[dict[str, Any]]) -> dict[str, Any]:
    selected = [c for c in cells if c.get("field") in REQUESTED_FIELDS]
    results = [classify_cell(c) for c in selected]
    results.sort(key=lambda r: (r["stock_code"], r["fiscal_year"] or 0, r["quarter"] or 0, r["report_type"] or "", r["field"] or ""))
    counts = Counter(r["classification"] for r in results)
    return {
        "read_only": True,
        "requested_fields": list(REQUESTED_FIELDS),
        "classification_vocabulary": list(CLASSIFICATIONS),
        "cells": results,
        "denominator": len(results),
        "coverage": {k: counts.get(k, 0) for k in CLASSIFICATIONS},
        "db_writes": 0,
        "winner_selection": False,
        "ledger_writes": 0,
        "exception_registration": 0,
    }


def load_input(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data.get("cells", data) if isinstance(data, (dict, list)) else []


def load_read_only_db() -> list[dict[str, Any]]:
    """Read the existing builder output only; no DDL, DML, or transaction commit."""
    from db_compat import connect_primary_db

    conn = connect_primary_db(readonly=True, timeout=900)
    rows = conn.execute(
        """SELECT stock_code, fiscal_year, report_type, field, value_krw,
                  fnguide_krw, account_id, account_nm, rcept_no, run_id
             FROM financial_extra_accounts
            WHERE field IN ('trade_other_receivables', 'long_borrowings')
            ORDER BY stock_code, fiscal_year, report_type, field"""
    ).fetchall()
    conn.close()
    out = []
    for r in rows:
        value, source_value = r[4], r[5]
        out.append({
            "stock_code": r[0], "fiscal_year": r[1], "quarter": 0,
            "report_type": r[2], "field": r[3],
            "evidence": {
                "definition": r[7], "basis": r[2], "period": f"FY{r[1]}",
                "unit": "KRW", "value": value, "source_value": source_value,
                "definition_match": None, "basis_match": None,
                "period_match": None, "unit_match": None,
                "source_identifiers": [x for x in (r[6], r[8], r[9]) if x],
                "unresolved_reasons": ["independent_definition_evidence_required"],
            },
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", type=Path, help="fixture/export JSON; if omitted, use read-only DB extraction")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    cells = load_input(args.input) if args.input else load_read_only_db()
    out = audit_cells(cells)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "denominator": out["denominator"], "coverage": out["coverage"], "db_writes": 0}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
