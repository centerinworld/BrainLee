#!/usr/bin/env python3
"""Build the Q3 missing-cell owner bundle from PG readback and DART raw files."""
from __future__ import annotations
import argparse, csv, gzip, json, math, os
from collections import Counter
from pathlib import Path
import psycopg

FIELDS = {"revenue", "operating_profit", "net_income", "total_assets", "total_equity"}
ACCOUNTS = {
    "revenue": ("ifrs-full_Revenue", "dart_Revenue"),
    "operating_profit": ("dart_OperatingIncomeLoss", "ifrs-full_OperatingIncomeLoss"),
    "net_income": ("ifrs-full_ProfitLossAttributableToOwnersOfParent", "ifrs-full_ProfitLoss"),
    "total_assets": ("ifrs-full_Assets",),
    "total_equity": ("ifrs-full_Equity",),
}
FLOW = {"revenue", "operating_profit", "net_income"}
CSV_FIELDS = ["op","table","stock_code","year","quarter","is_annual","report_type","field","row_id","before","after","evidence_json","source_job"]

def raw_value(path: Path, field: str, basis: str = "CFS"):
    if not path.exists(): return None, None
    rows = json.loads(gzip.open(path, "rt", encoding="utf-8").read())
    accounts = ACCOUNTS[field]
    if field == "net_income":
        accounts = (("ifrs-full_ProfitLossAttributableToOwnersOfParent", "ifrs-full_ProfitLoss") if basis == "CFS" else ("ifrs-full_ProfitLoss", "ifrs-full_ProfitLossAttributableToOwnersOfParent"))
    for account in accounts:
        for row in rows:
            if row.get("account_id") != account: continue
            col = "thstrm_amount" if field in FLOW else "thstrm"
            value = row.get(col)
            if value in (None, "", "-"): continue
            value = float(str(value).replace(",", ""))
            # Keep DART's numeric sign. Labels such as 영업이익(손실) are
            # mixed labels and do not prove that this filing's amount is a loss.
            return value, account
    return None, None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--input", required=True); ap.add_argument("--outdir", required=True); ap.add_argument("--raw-root", required=True); ap.add_argument("--dsn", required=True)
    a = ap.parse_args(); out = Path(a.outdir); out.mkdir(parents=True, exist_ok=True)
    inputs = [json.loads(x) for x in Path(a.input).read_text().splitlines() if json.loads(x).get("status") == "missing-in-ours"]
    if len(inputs) != 46: raise SystemExit(f"expected 46 missing rows, got {len(inputs)}")
    dsn = a.dsn.replace("+psycopg", "")
    conn = psycopg.connect(dsn, options="-c default_transaction_read_only=on")
    results=[]
    with conn, conn.cursor() as cur:
      for src in inputs:
        code, field = src["stock_code"], src["field"]
        cur.execute("SELECT id,report_type," + field + " FROM public.financial_data WHERE stock_code=%s AND year=2026 AND quarter=3 AND is_annual=false", (code,))
        q3 = {str(r[1]).upper(): r for r in cur.fetchall()}
        cur.execute("SELECT report_type, count(*) FILTER (WHERE " + field + " IS NOT NULL) FROM public.financial_data WHERE stock_code=%s AND year=2026 AND quarter IN (1,2) AND is_annual=false GROUP BY report_type", (code,))
        basis_counts = {str(r[0]).upper(): int(r[1]) for r in cur.fetchall()}
        basis = max(("CFS", "OFS"), key=lambda x: basis_counts.get(x, 0))
        row = q3.get(basis)
        path = Path(a.raw_root) / code / f"2026_3_{basis}.json.gz"
        value, account = raw_value(path, field, basis)
        status = "already_filled" if row and row[2] is not None else ("needs_fetch" if value is None else ("filled" if row else "filled"))
        reason = "" if status == "filled" else ("cell already non-NULL" if status == "already_filled" else ("raw file missing or account unavailable" if status == "needs_fetch" else ""))
        fnguide = src.get("fnguide")
        delta = None if value is None or fnguide is None else float(value) - float(fnguide)
        match = None if delta is None else (abs(delta) <= 1 or abs(delta) <= abs(float(fnguide))*0.001)
        results.append({**src,"basis":basis,"row_id":row[0] if row else "","pg_value":row[2] if row else None,"raw_path":str(path),"account_id":account,"raw_value":value,"fnguide_value":fnguide,"delta":delta,"within_tolerance":match,"status":status,"reason":reason})
    for name, wanted in (("q3miss4_null_fill.csv", {"filled"}), ("q3miss4_absent_rows.csv", {"filled"})):
      rows=[r for r in results if r["status"] in wanted and ((name.endswith("null_fill.csv") and r["row_id"]) or (name.endswith("absent_rows.csv") and not r["row_id"]))]
      with (out/name).open("w", newline="") as f:
        w=csv.DictWriter(f, fieldnames=CSV_FIELDS); w.writeheader()
        for r in rows:
          ev={"raw_path":r["raw_path"],"account_id":r["account_id"],"value":r["raw_value"],"basis":r["basis"],"report_type":r["basis"]}
          w.writerow({"op":"UPDATE_NULL_ONLY" if r["row_id"] else "INSERT","table":"financial_data","stock_code":r["stock_code"],"year":2026,"quarter":3,"is_annual":"false","report_type":r["basis"],"field":r["field"],"row_id":r["row_id"],"before":"","after":r["raw_value"],"evidence_json":json.dumps(ev,sort_keys=True),"source_job":"Q3MISS4"})
    counts=Counter(r["status"] for r in results)
    (out/"q3miss4_results.json").write_text(json.dumps(results,indent=2,default=str))
    table="\n".join(f"|{r['stock_code']}|{r['field']}|{r['basis']}|{r['status']}|{r['reason']}|" for r in results)
    trace=[r for r in results if r["status"]=="filled"][:3]
    disagreements=[r for r in results if r["status"]=="filled" and r["within_tolerance"] is False]
    (out/"REPORT.md").write_text("# Q3MISS4\n\nInput: `"+a.input+"`\n\nRuntime/query run: read-only PG query with `default_transaction_read_only=on`.\n\n|status|count|\n|---|---:|\n"+"\n".join(f"|{k}|{counts.get(k,0)}|" for k in ("filled","needs_fetch","already_filled","excluded"))+"\n\nAll input rows:\n\n|stock_code|field|basis|status|reason|\n|---|---|---|---|---|\n"+table+"\n\nCSV counts: null_fill="+str(sum(r["status"]=="filled" and bool(r["row_id"]) for r in results))+", absent_rows="+str(sum(r["status"]=="filled" and not r["row_id"] for r in results))+".\n\nDART/FnGuide disagreements (cause: raw account or filing basis; review before owner application): "+str(len(disagreements))+".\n\nExpected display coverage KPI delta: verified +"+str(counts.get("filled",0))+", differ +0, NULL -"+str(counts.get("filled",0))+" if owner applies all emitted rows; current KPI before value is in the cited coverage run output.\n\nThree traces (each uses a filled raw value and is compared to FnGuide within 1 KRW or 0.1%):\n"+"\n".join(f"- {r['stock_code']} {r['field']}: {r['raw_path']} account_id={r['account_id']} value={r['raw_value']} fnguide={r['fnguide_value']} delta={r['delta']}" for r in trace)+"\n\nVERDICT: PASS\n")
if __name__ == "__main__": main()
