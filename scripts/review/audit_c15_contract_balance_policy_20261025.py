#!/usr/bin/env python3
"""Read-only impact audit for C15 policy B.

This deliberately does not add columns or rewrite ``order_backlog``.  It
estimates the impact of persisting ``source_kind`` and excluding contract
balances from the operational projection.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from collectors.dart_backlog_collector import classify_backlog_source
from db_compat import connect_primary_db


OUT = Path(__file__).resolve().parents[2] / "research_outputs" / "c15_contract_balance_policy_audit_20261025.json"


def main() -> int:
    conn = connect_primary_db(timeout=60, readonly=True)
    try:
        rows = conn.execute(
            """
            SELECT ob.stock_code, ob.year, ob.quarter, ob.report_type,
                   ob.backlog_amount, dbq.backlog_amount_krw,
                   dbq.backlog_confidence, dbq.source_excerpt, dbq.parser_version
            FROM order_backlog ob
            JOIN dart_backlog_quarterly dbq
              ON dbq.stock_code=ob.stock_code
             AND dbq.fiscal_year=ob.year
             AND dbq.fiscal_quarter=ob.quarter
            WHERE ob.backlog_amount > 0
              AND dbq.backlog_confidence >= 0.95
            ORDER BY ob.stock_code, ob.year, ob.quarter, ob.report_type
            """
        ).fetchall()
        all_rows = conn.execute(
            """SELECT stock_code, fiscal_year, fiscal_quarter, report_type,
                      backlog_amount_krw, backlog_confidence, source_excerpt,
                      parser_version
                 FROM dart_backlog_quarterly
                ORDER BY stock_code, fiscal_year, fiscal_quarter, report_type"""
        ).fetchall()
        stock_meta = {
            row[0]: {"stock_name": row[1], "sector_large": row[2], "sector_mid": row[3]}
            for row in conn.execute(
                "SELECT stock_code, stock_name, sector_large, sector_mid FROM stock_universe"
            ).fetchall()
        }
    finally:
        conn.close()

    kinds = Counter()
    parser_versions = Counter()
    construction_contract_balance = 0
    for row in all_rows:
        kinds[classify_backlog_source(row[6] or "")] += 1
        parser_versions[row[7] or "<null>"] += 1
        if re.search(r"(?:공사|건설|조선|해양|플랜트|설치)\s*계약\s*(?:잔액|잔고)", row[6] or "", re.IGNORECASE):
            construction_contract_balance += 1

    current_keys = set()
    b2_keys = set()
    b1_keys = set()
    current_codes = set()
    b2_codes = set()
    b1_codes = set()
    construction_input_rows = 0
    construction_input_codes = set()
    lost_kind_counts = Counter()
    lost_by_code = Counter()
    lost_kind_by_code = {}
    lost_examples = {}
    duplicate_key_count = 0
    for row in rows:
        key = (row[0], row[1], row[2], row[3])
        if key in current_keys:
            duplicate_key_count += 1
        current_keys.add(key)
        current_codes.add(row[0])
        kind = classify_backlog_source(row[7] or "")
        keep_b2 = kind == "order_backlog"
        keep_b1 = kind in {"order_backlog", "construction_contract_balance"}
        if keep_b2:
            b2_keys.add(key); b2_codes.add(row[0])
        if keep_b1:
            b1_keys.add(key); b1_codes.add(row[0])
        if not keep_b2:
            lost_by_code[row[0]] += 1
            lost_kind_by_code.setdefault(row[0], Counter())[kind] += 1
            lost_kind_counts[kind] += 1
            lost_examples.setdefault(row[0], row[7][:180] if row[7] else "")
        if kind == "construction_contract_balance":
            construction_input_rows += 1
            construction_input_codes.add(row[0])

    current_strategy_rows = len(current_keys)
    policy_strategy_rows = len(b2_keys)
    b1_strategy_rows = len(b1_keys)
    lost_codes = sorted(current_codes - b2_codes)
    excluded_projection = current_strategy_rows - policy_strategy_rows
    eligible_projection = policy_strategy_rows
    samples = {"contract_balance": [], "construction_contract_balance": [], "contract_liability": [], "mixed_review": [], "unknown": []}
    for row in all_rows:
        excerpt = row[6] or ""
        kind = classify_backlog_source(excerpt)
        if kind in samples and len(samples[kind]) < 10:
            samples[kind].append({
                "stock_code": row[0], "year": row[1], "quarter": row[2],
                "report_type": row[3], "amount_krw": row[4],
                "confidence": row[5], "excerpt": excerpt[:300],
            })

    lost_company_rows = []
    for code in lost_codes:
        kinds_for_code = lost_kind_by_code[code]
        lost_company_rows.append({
            "stock_code": code,
            **stock_meta.get(code, {"stock_name": None, "sector_large": None, "sector_mid": None}),
            "lost_rows": lost_by_code[code],
            "dominant_kind": kinds_for_code.most_common(1)[0][0],
            "kind_counts": dict(kinds_for_code),
            "excerpt_sample": lost_examples.get(code, ""),
        })

    result = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "read_only": True,
        "db_writes": 0,
        "policy": "B",
        "source_kind_counts": dict(kinds),
        "parser_version_counts": dict(parser_versions),
        "operational_projection_eligible_rows": eligible_projection,
        "policy_excluded_or_held_rows": excluded_projection,
        "current_strategy_input_rows_confidence_only": current_strategy_rows,
        "policy_strategy_input_rows": policy_strategy_rows,
        "policy_b1_strategy_input_rows": b1_strategy_rows,
        "policy_b1_rows_restored_vs_b2": b1_strategy_rows - policy_strategy_rows,
        "policy_b1_codes_restored_vs_b2": len(b1_codes - b2_codes),
        "construction_rows_in_current_strategy_input": construction_input_rows,
        "construction_codes_in_current_strategy_input": len(construction_input_codes),
        "rows_removed_by_kind": dict(lost_kind_counts),
        "strategy_rows_removed_by_policy": current_strategy_rows - policy_strategy_rows,
        "current_strategy_input_codes": len(current_codes),
        "policy_strategy_input_codes": len(b2_codes),
        "policy_b1_strategy_input_codes": len(b1_codes),
        "codes_with_no_policy_rows": len(lost_codes),
        "current_strategy_join_duplicate_rows": duplicate_key_count,
        "lost_company_rows": lost_company_rows,
        "construction_contract_balance_rows": construction_contract_balance,
        "samples": samples,
        "next_step": "migration_requires_explicit_apply_approval",
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"artifact={OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
