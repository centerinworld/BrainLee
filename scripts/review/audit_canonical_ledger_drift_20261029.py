#!/usr/bin/env python3
"""Deterministic read-only ledger/canonical drift audit; no apply mode."""
from __future__ import annotations
import argparse, hashlib, json, sqlite3, sys
from collections import Counter
from pathlib import Path

KEY=("stock","year","quarter","statement_scope","field")
FIELDS=("revenue","operating_profit","net_income","total_assets","total_liabilities","total_equity")
def norm(x):
    return {"stock":str(x.get("stock",x.get("stock_code",""))),"year":x.get("year"),"quarter":x.get("quarter"),"statement_scope":str(x.get("statement_scope",x.get("report_type",""))),"field":str(x.get("field","")),"unit":str(x.get("unit",x.get("source_unit","")) or ""),"source":str(x.get("source",x.get("data_source","")) or ""),"value":x.get("value"),"source_version":str(x.get("source_version",x.get("rule_version","")) or "")}
def digest(rows):
    ordered=sorted((norm(r) for r in rows),key=lambda r: json.dumps(r,ensure_ascii=False,sort_keys=True,separators=(",",":")))
    s="".join(json.dumps(r,ensure_ascii=False,sort_keys=True,separators=(",",":"))+"\n" for r in ordered)
    return hashlib.sha256(s.encode()).hexdigest()
def compare(ledger,canonical):
    l=[norm(x) for x in ledger]; c=[norm(x) for x in canonical]; lg={}; cg={}
    for r in l: lg.setdefault(tuple(r[k] for k in KEY),[]).append(r)
    for r in c: cg.setdefault(tuple(r[k] for k in KEY),[]).append(r)
    out=[]
    for k in sorted(set(lg)|set(cg),key=lambda z:tuple("" if v is None else str(v) for v in z)):
        ls,cs=lg.get(k,[]),cg.get(k,[]); rec=dict(zip(KEY,k)); rec["ledger_hash"]=digest(ls); rec["canonical_hash"]=digest(cs)
        if len(ls)>1 or len(cs)>1: why="ambiguous_duplicate"
        elif not cs: why="missing_canonical"
        elif not ls: why="missing_ledger"
        else:
            a,b=ls[0],cs[0]
            rec.update({"ledger_unit":a["unit"],"canonical_unit":b["unit"],"ledger_source":a["source"],"canonical_source":b["source"],"ledger_source_version":a["source_version"],"canonical_source_version":b["source_version"]})
            if a["unit"]!=b["unit"] or a["source"]!=b["source"] or a["source_version"]!=b["source_version"] or (a["value"] is None)!=(b["value"] is None) or (a["value"] is None and b["value"]==0) or (b["value"] is None and a["value"]==0): why="scope_mismatch"
            elif a["value"]!=b["value"]: why="value_drift"
            else: why="match"
        rec["classification"]=why
        if ls: rec["ledger_value"]=ls[0]["value"]
        if cs: rec["canonical_value"]=cs[0]["value"]
        out.append(rec)
    return out,dict(sorted(Counter(r["classification"] for r in out).items()))
def fixture(p):
    x=json.loads(Path(p).read_text()); return x if isinstance(x,list) else x.get("rows",[])
def db_rows(path,table):
    con=sqlite3.connect(f"file:{Path(path).resolve()}?mode=ro",uri=True)
    available={r[1] for r in con.execute(f"PRAGMA table_info({table})")}
    if not available:
        raise ValueError(f"missing table: {table}")
    wanted=["stock_code","year","quarter","report_type","data_source","source_row_id","rule_version"]+list(FIELDS)
    expr=[c if c in available else f"NULL AS {c}" for c in wanted]
    order=[c for c in ("stock_code","year","quarter","report_type") if c in available]
    order_sql=" ORDER BY "+",".join(order) if order else ""
    cols=",".join(wanted); out=[]
    for row in con.execute(f"SELECT {','.join(expr)} FROM {table}{order_sql}"):
        d=dict(zip(cols.split(","),row))
        out += [{**d,"field":f,"value":d[f]} for f in FIELDS if d[f] is not None]
    con.close()
    return out
def main(argv=None):
    p=argparse.ArgumentParser(); p.add_argument("--db"); p.add_argument("--ledger-file"); p.add_argument("--canonical-file"); a=p.parse_args(argv)
    if a.db and (a.ledger_file or a.canonical_file) or not a.db and not (a.ledger_file and a.canonical_file): p.error("provide --db or both fixture files")
    l,c=(db_rows(a.db,"financial_data"),db_rows(a.db,"canonical_financial_data")) if a.db else (fixture(a.ledger_file),fixture(a.canonical_file)); records,counts=compare(l,c)
    print(json.dumps({"schema_version":"canonical-ledger-drift-v1","read_only":True,"db_writes":0,"network_calls":0,"input_counts":{"ledger":len(l),"canonical":len(c)},"output_count":len(records),"counts":counts,"input_hashes":{"ledger":digest([norm(x) for x in l]),"canonical":digest([norm(x) for x in c])},"records":records},ensure_ascii=False,sort_keys=True,separators=(",",":")))
if __name__=="__main__": main()
