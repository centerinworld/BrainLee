"""Finalize B-63's 14 CapEx null/mismatch candidates from fresh ledger reads."""
import hashlib, json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
SRC = ROOT / "research_outputs/sessionB_capex_and14_candidates_20261107.json"
OUT = ROOT / "research_outputs/sessionB_capex_and14_candidates_v1_20261107.json"

def main():
    src = json.loads(SRC.read_text())
    rows = []
    conn = connect_primary_db(readonly=True, timeout=900)
    try:
        for item in src["candidates"]:
            assert len(item["row_ids"]) == 1
            row_id = int(item["row_ids"][0])
            row = conn.execute("select id,capex,capex_q from cash_flow_data where id=%s", (row_id,)).fetchone()
            if row is None:
                continue
            before = row[2] if item["key"][4] == "capex_q" else row[1]
            after = float(item["policy_value"])
            fg = float(item["fnguide_value"])
            assert abs(after - fg) <= 2_000_000 or abs(after - fg) / max(abs(fg), 1) <= .005
            assert before is None or abs(after - fg) < abs(float(before) - fg)
            evidence = item["dart_sources"]
            rows.append({
                "table": "cash_flow_data", "row_id": row_id,
                "stock_code": item["key"][0], "year": item["key"][1],
                "quarter": item["key"][2], "report_type": item["key"][3],
                "field": item["key"][4], "op": "UPDATE", "before": before,
                "after": after, "source": "dart_capex_ppe",
                "as_of": datetime.now(timezone.utc).isoformat(),
                "rcept_no": evidence[0].get("rcept_no"),
                "rcept_nos": [x.get("rcept_no") for x in evidence if x.get("rcept_no")],
                "account_ids": [x.get("account_id") for x in evidence if x.get("account_id")],
                "account_rows": item.get("account_rows", []),
                "formula": "Q3 YTD minus Q2 YTD = 3M" if item["key"][2] == 3 else "YTD policy value",
                "fnguide_value": fg,
                "raw_paths": [x.get("path") for x in evidence if x.get("path")],
            })
    finally:
        conn.close()
    assert len(rows) == len(src["candidates"])
    h = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    out = {"run_id":"B63-capex-and14-v1-20261107", "read_only":True, "db_writes":0,
           "candidates":rows, "row_missing":[], "summary":{"candidate_hash":h, "count":len(rows),
           "tolerance":"KRW absolute 2,000,000; foreign 0.5%", "fnguide_not_source":True},
           "source":str(SRC)}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({"output":str(OUT),"count":len(rows),"candidate_hash":h}, ensure_ascii=False))

if __name__ == "__main__": main()
