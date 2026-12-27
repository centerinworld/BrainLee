#!/usr/bin/env python3
"""Read-only audit of annual CFS ledger rows without matching DART raw files."""
from __future__ import annotations

import csv
import gzip
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_fnltt"
OUT_DIR = ROOT / "research_outputs" / "financial_rereview_20261002"
OUT_JSON = OUT_DIR / "cfs_db_rows_without_dart_raw_20261022.json"
OUT_CSV = OUT_DIR / "cfs_db_rows_without_dart_raw_20261022.csv"

import sys
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402


def _raw_paths(code: str, year: int, kind: str) -> list[Path]:
    return sorted((RAW / code).glob(f"{year}_*_{kind}.json.gz"))


def _raw_has_data(path: Path) -> bool:
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
        return bool(payload.get("list")) if isinstance(payload, dict) else bool(payload)
    except Exception:
        return False


def main() -> None:
    with connect_primary_db(timeout=600, readonly=True) as conn:
        rows = [dict(r) for r in conn.execute(
            """
            SELECT stock_code, year, quarter, is_annual, report_type,
                   data_source, updated_at
              FROM cash_flow_data
             WHERE report_type = 'CFS' AND is_annual = TRUE
             ORDER BY stock_code, year, quarter NULLS LAST
            """
        ).fetchall()]

    audited = []
    counts = Counter()
    for row in rows:
        code = str(row["stock_code"])
        year = int(row["year"])
        cfs = _raw_paths(code, year, "CFS")
        ofs = _raw_paths(code, year, "OFS")
        cfs_data = [p for p in cfs if _raw_has_data(p)]
        ofs_data = [p for p in ofs if _raw_has_data(p)]
        if cfs_data:
            status = "CFS_RAW_AVAILABLE"
        elif ofs_data:
            status = "CFS_RAW_MISSING_OFS_RAW_AVAILABLE"
        else:
            status = "CFS_AND_OFS_RAW_MISSING"
        counts[status] += 1
        audited.append({
            "stock_code": code,
            "year": year,
            "quarter": row.get("quarter"),
            "data_source": row.get("data_source"),
            "updated_at": row.get("updated_at"),
            "status": status,
            "cfs_raw_files": [str(p.relative_to(ROOT.parent)) for p in cfs_data],
            "ofs_raw_files": [str(p.relative_to(ROOT.parent)) for p in ofs_data],
        })

    missing = [r for r in audited if r["status"] != "CFS_RAW_AVAILABLE"]
    result = {
        "checked_at": datetime.now().isoformat(timespec="seconds"),
        "read_only": True,
        "db_writes": 0,
        "query_scope": "cash_flow_data.report_type=CFS AND is_annual=TRUE",
        "db_cfs_rows": len(audited),
        "status_counts": dict(counts),
        "missing_cfs_raw_rows": len(missing),
        "rows": missing,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    with OUT_CSV.open("w", newline="", encoding="utf-8-sig") as fh:
        fields = ["stock_code", "year", "quarter", "data_source", "updated_at", "status", "cfs_raw_files", "ofs_raw_files"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in missing:
            writer.writerow({**row, "cfs_raw_files": "|".join(row["cfs_raw_files"]), "ofs_raw_files": "|".join(row["ofs_raw_files"])})
    print(json.dumps({"db_cfs_rows": len(audited), "status_counts": dict(counts), "missing_cfs_raw_rows": len(missing)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
