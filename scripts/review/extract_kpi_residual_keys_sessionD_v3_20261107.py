#!/usr/bin/env python3
"""Extract the post-#78 fixed-baseline KPI residual key set, read-only."""

import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from db_compat import connect_primary_db
from scripts.review.build_field_verification_20261003 import fiscal_scope_sets

INPUT = ROOT / "research_outputs" / "kpi_after_b69_20261107_baseline_dryrun.json"
OUTPUT = ROOT / "research_outputs" / "kpi_residual_keys_sessionD_v3_20261107.json"
AREAS = {
    "손익·재무상태": {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"},
    "현금흐름": {"operating_cf", "investing_cf", "financing_cf", "operating_cf_q", "investing_cf_q", "financing_cf_q"},
    "CapEx": {"capex", "capex_q"},
}
EXPECTED = {"손익·재무상태": 7, "현금흐름": 0, "CapEx": 190}


def main():
    dryrun = json.loads(INPUT.read_text())
    conn = connect_primary_db(readonly=True)
    baseline_id = conn.execute(
        "SELECT baseline_id FROM financial_field_baseline ORDER BY created_at DESC LIMIT 1"
    ).fetchone()[0]
    baseline = {
        tuple(row)
        for row in conn.execute(
            "SELECT stock_code, year, quarter, report_type, field "
            "FROM financial_field_baseline WHERE baseline_id=%s", (baseline_id,)
        ).fetchall()
    }
    exceptions = {
        tuple(row[:5])
        for row in conn.execute(
            "SELECT stock_code, year, quarter, report_type, field "
            "FROM financial_field_exception"
        ).fetchall()
    }
    reit, nondec, _unknown = fiscal_scope_sets(conn)
    excluded = reit | nondec
    rows = []
    for row in dryrun["rows"]:
        key = tuple(row[:5])
        area = next((name for name, fields in AREAS.items() if row[4] in fields), None)
        if (
            area
            and row[0] not in excluded
            and key in baseline
            and row[8] in {"원인 조사", "미확인(DB 없음)"}
            and key not in exceptions
        ):
            rows.append({
                "stock_code": row[0], "year": row[1], "quarter": row[2],
                "report_type": row[3], "field": row[4], "area": area,
                "status": row[8], "db_value": row[5],
                "fnguide_value": row[6], "naver_value": row[7],
            })
    rows.sort(key=lambda x: (list(AREAS).index(x["area"]), x["stock_code"], x["year"], x["quarter"], x["report_type"], x["field"]))
    counts = {area: sum(row["area"] == area for row in rows) for area in AREAS}
    if counts != EXPECTED:
        raise SystemExit(f"residual_count_mismatch: expected={EXPECTED} actual={counts}")
    key_bytes = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()
    payload = {
        "source_dryrun": str(INPUT), "baseline_id": baseline_id,
        "definition": "fixed baseline, current scope, 원인 조사/미확인 only, exceptions and 해당 없음 excluded, D&A excluded",
        "actual_remaining_formula": "len(sub) - confirmed - explained_exception (build_field_verification_20261003.py:141-145)",
        "counts": counts, "rows": rows,
        "key_sha256": hashlib.sha256(key_bytes).hexdigest(),
    }
    raw = json.dumps(payload, ensure_ascii=False, indent=1).encode()
    payload["file_sha256"] = hashlib.sha256(raw).hexdigest()
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps({"counts": counts, "rows": len(rows), "key_sha256": payload["key_sha256"], "file_sha256": payload["file_sha256"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
