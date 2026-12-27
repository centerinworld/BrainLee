#!/usr/bin/env python3
"""Read-only inventory of CFS rows where only an OFS DART raw file exists."""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_fnltt"
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

def main():
    out = {"checked_at": datetime.now().isoformat(timespec="seconds"), "read_only": True, "db_writes": 0}
    with connect_primary_db(timeout=600, readonly=True) as c:
        fin = [dict(r) for r in c.execute("SELECT stock_code,year,quarter,report_type,revenue,net_income FROM financial_data WHERE report_type='CFS'").fetchall()]
        cf = [dict(r) for r in c.execute("SELECT stock_code,year,quarter,report_type,depreciation FROM cash_flow_data WHERE report_type='CFS'").fetchall()]
    def classify(row):
        code, year, q = str(row["stock_code"]), int(row["year"]), int(row["quarter"] or 0)
        cfs = (RAW / code / f"{year}_{q}_CFS.json.gz").exists()
        ofs = (RAW / code / f"{year}_{q}_OFS.json.gz").exists()
        return cfs, ofs
    def collect(rows):
        no_cfs = [r for r in rows if not classify(r)[0] and classify(r)[1]]
        return {"db_cfs_rows": len(rows), "only_ofs_raw_rows": len(no_cfs), "examples": no_cfs[:100]}
    out["financial_data"] = collect(fin)
    out["cash_flow_data"] = collect(cf)
    path = ROOT / "research_outputs" / "a6_cfs_ofs_copy_audit_20261022.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({k: {x:y for x,y in v.items() if x != "examples"} for k,v in out.items() if isinstance(v,dict)}, ensure_ascii=False))
if __name__ == "__main__": main()
