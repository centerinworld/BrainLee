"""B-16 CapEx reclassification, read-only.

All DART account selection goes through fin_truth.select_cf_total.  This run
records raw provenance even when extraction fails; it never writes ledger rows.
"""
from __future__ import annotations
import gzip, hashlib, json, sys, traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import fin_norm, fin_truth
from db_compat import connect_primary_db

KEY = ROOT / "research_outputs/kpi_unresolved_keys_field_verif_20261104_080533.json"
OUT = ROOT / "research_outputs/sessionB_capex_v16_20261106.json"
V15 = ROOT / "research_outputs/sessionB_capex_v15_20261104.json"

def n(v):
    try: return None if v in (None, "", "-") else float(str(v).replace(",", ""))
    except Exception: return None

def close(a, b):
    return a is not None and b is not None and abs(float(a)-float(b)) <= max(2_000_000, abs(float(b))*.005)

def raw_path(code, y, q, fs):
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(y), 0 if int(q) in (0,4) else int(q))
    return fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"

def load_rows(code, y, q, fs):
    p = raw_path(code,y,q,fs)
    if not p.exists(): return None, p, "RAW_FILE_MISSING"
    try: return json.loads(gzip.decompress(p.read_bytes())), p, None
    except Exception as e: return None, p, f"RAW_PARSE_ERROR:{type(e).__name__}"

def selected(code,y,q,fs):
    rows,p,err=load_rows(code,y,q,fs)
    if rows is None: return {"path":str(p),"rows":None,"hit":None,"reason":err}
    hit=fin_truth.select_cf_total(rows,"capex")
    if hit is None:
        return {"path":str(p),"rows":rows,"hit":None,"reason":"CAPEX_ACCOUNT_NOT_FOUND"}
    return {"path":str(p),"rows":rows,"hit":hit,"reason":None}

def cumulative(code,y,q,fs,memo):
    k=(str(code),int(y),int(q),str(fs))
    if k in memo: return memo[k]
    s=selected(*k); h=s["hit"]
    v=n(h.get("thstrm_amount")) if h else None
    memo[k]=(v,s); return memo[k]

def dart_value(code,y,q,fs,memo):
    s=selected(code,y,q,fs); h=s["hit"]
    if h is None: return None,s
    if q==0: return n(h.get("thstrm_amount")),s
    if q==1:
        return n(h.get("thstrm_q_amount")) if n(h.get("thstrm_q_amount")) is not None else n(h.get("thstrm_amount")),s
    if q in (2,3):
        direct=n(h.get("thstrm_q_amount"))
        if direct is not None: return direct,s
        cur=n(h.get("thstrm_amount")); prev,ps=cumulative(code,y,q-1,fs,memo)
        return (cur-prev if cur is not None and prev is not None else None),s
    annual,as_=dart_value(code,y,0,fs,memo); q3,q3s=cumulative(code,y,3,fs,memo)
    return (annual-q3 if annual is not None and q3 is not None else None),s

def period(y,q):
    if q==0: return f"{y}-01-01",f"{y}-12-31"
    if q==4: return f"{y}-01-01",f"{y}-12-31"
    return f"{y}-01-01",f"{y}-{q*3:02d}-{'31' if q in (1,3) else '30'}"

def retry_dart_errors(limit=3):
    """Capture three failed DART calls without saving raw data or ledger rows."""
    old = ROOT / "research_outputs/sessionB_capex_v14_20261104.json"
    try:
        from dart_key_manager import RotatingOpenDartReader
        payload=json.loads(old.read_text(encoding="utf-8"))
        targets=[]
        for e in payload.get("raw_inventory_check",{}).get("fetch_errors",[]):
            k=(str(e.get("stock_code")),int(e.get("year")),str(e.get("report_code")),str(e.get("report_type")))
            if k not in targets: targets.append(k)
        reader=RotatingOpenDartReader(quota_keys=["KEY1","KEY2","KEY3","KEY4"])
        result=[]
        for code,year,report,fs in targets[:limit]:
            try:
                df=reader.finstate_all(code,year,report,fs_div=fs)
                result.append({"stock_code":code,"year":year,"report_code":report,"report_type":fs,"status":"ok","rows":0 if df is None else len(df)})
            except Exception as exc:
                msg=str(exc).splitlines()[0][:500]
                result.append({"stock_code":code,"year":year,"report_code":report,"report_type":fs,"status":"error","exception":type(exc).__name__,"message":msg,"key_redacted":True})
        return {"attempted":len(result),"results":result,"raw_or_ledger_writes":0}
    except Exception as exc:
        return {"attempted":0,"results":[],"error":type(exc).__name__+":"+str(exc).splitlines()[0],"raw_or_ledger_writes":0}

def get_fg(conn):
    out={}
    for r in conn.execute("select stock_code,year,quarter,report_type,capex,fetched_at,source_url from financial_source_snapshot where data_source='fnguide' and fetched_at is not null order by fetched_at desc"):
        k=(str(r[0]),int(r[1]),int(r[2]),str(r[3])); out.setdefault(k,{"value":n(r[4]),"fetched_at":str(r[5]),"source_url":r[6]})
    return out

def main():
    doc=json.loads(KEY.read_text()); keys=doc["areas"]["CapEx"]["keys"]; assert len(keys)==988
    conn=connect_primary_db(readonly=True,timeout=900)
    fg=get_fg(conn); ledger=defaultdict(list)
    for r in conn.execute("select id,stock_code,year,quarter,report_type,capex,capex_q from cash_flow_data"):
        if r[2] is not None and r[3] is not None and r[4] is not None: ledger[(str(r[1]),int(r[2]),int(r[3]),str(r[4]))].append(r)
    pit={}
    for r in conn.execute("select distinct on(stock_code,fiscal_year,fiscal_quarter,report_type) stock_code,fiscal_year,fiscal_quarter,report_type,value from financial_facts_pit where field='capex' order by stock_code,fiscal_year,fiscal_quarter,report_type,available_at desc,source_rcept_no desc"):
        pit[(str(r[0]),int(r[1]),int(r[2]),str(r[3]))]=n(r[4])
    conn.close()
    memo={}; counts=Counter(); cells=[]; exception=[]; candidates=[]; dart_only=[]; pit_cross=Counter(); diagnosis=[]
    for x in keys:
        code=str(x["stock_code"]); y=int(x["year"]); q=int(x["quarter"]); fs=str(x["report_type"]); k=(code,y,q,fs)
        db=n(x.get("db_value")); dv,s=dart_value(code,y,q,fs,memo); h=s.get("hit")
        snap=fg.get(k); fgv=snap.get("value") if snap else None
        try: fresh=snap is not None and datetime.fromisoformat(snap["fetched_at"].replace("Z","+00:00")) >= datetime.now(timezone.utc)-timedelta(days=30)
        except Exception: fresh=False
        why=None
        if s.get("reason") == "RAW_FILE_MISSING": bucket="dart_raw_missing"; why=s["reason"]
        elif dv is None: bucket="dart_value_missing"; why=s.get("reason") or "PERIOD_VALUE_MISSING"
        elif close(db,dv): bucket="db_matches_dart"
        elif fresh and close(fgv,dv): bucket="candidate"
        elif not fresh or fgv is None: bucket="candidate_dart_only"
        else: bucket="other"; why="DART_FNGUIDE_MISMATCH"
        counts[bucket]+=1
        ps,pe=period(y,q)
        rec={"stock_code":code,"year":y,"quarter":q,"report_type":fs,"field":"capex","db_value":db,"dart_value":dv,"reason":why,"classification":bucket,
             "raw_path":s.get("path"),"rcept_no":h.get("rcept_no") if h else None,"report_code":h.get("reprt_code") or h.get("report_code") if h else None,
             "account_id":h.get("account_id") if h else None,"account_nm":h.get("account_nm") if h else None,"period_start":ps,"period_end":pe,
             "fnguide_value":fgv,"fnguide_diff":(None if fgv is None or dv is None else fgv-dv),"fetched_at":snap.get("fetched_at") if snap else None}
        if bucket=="db_matches_dart":
            rec.update({"exception_reason_code":"CAPEX_DART_MATCH_FNGUIDE_DIFF","approved_basis":"DART capex_ppe original; FnGuide differs; <=2M/0.5% DB-vs-DART","threshold":"abs<=2000000_or_0.5%","applied":False})
            exception.append(rec)
        elif bucket=="candidate": candidates.append(rec)
        elif bucket=="candidate_dart_only": dart_only.append(rec)
        cells.append(rec)
        pv=pit.get(k)
        if pv is None: pit_cross["pit_missing"]+=1
        elif dv is None: pit_cross["pit_value_no_dart"]+=1
        elif close(pv,dv): pit_cross["pit_matches_dart"]+=1
        else: pit_cross["pit_differs_from_dart"]+=1
        if bucket=="dart_value_missing" and len(diagnosis)<20 and s.get("rows") is not None:
            cf=[r for r in s["rows"] if r.get("sj_div")=="CF"]
            rec["diagnostic_accounts"]=[{"account_id":r.get("account_id"),"account_nm":r.get("account_nm"),"thstrm_amount":r.get("thstrm_amount"),"thstrm_q_amount":r.get("thstrm_q_amount")} for r in cf if any(t in str(r.get("account_nm","")) for t in ("유형","건설","취득","자산","무형")) or "Purchase" in str(r.get("account_id",""))]
            diagnosis.append({"cell":rec,"why":why})
    assert sum(counts.values())==988
    cand_hash=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()
    reason_counts=Counter(d["cell"].get("reason") for d in diagnosis)
    out={"run_id":"B16-capex-20261106","generated_at":datetime.now(timezone.utc).isoformat(),"db_writes":0,"read_only":True,
         "input_sha256":hashlib.sha256(KEY.read_bytes()).hexdigest(),"counts":dict(counts),"all_cells":cells,"candidate":candidates,"candidate_dart_only":dart_only,
         "candidate_hash":cand_hash,"explained_exception_dry_run":{"count":len(exception),"rows":exception,"applied":False},
         "pit_cross_tab":dict(pit_cross),"diagnosis_20":diagnosis,"diagnosis_20_reason_counts":dict(reason_counts),
         "dart_error_retry":retry_dart_errors(3),
         "source_contract":{"capex_account":"fin_truth.select_cf_total(rows,'capex')","q4":"annual thstrm minus Q3 cumulative thstrm (D-6)","quarter":"thstrm_q when present, otherwise cumulative difference","db_writes":0}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"counts":dict(counts),"candidate":len(candidates),"candidate_dart_only":len(dart_only),"pit":dict(pit_cross),"candidate_hash":cand_hash},ensure_ascii=False))

if __name__=='__main__': main()
