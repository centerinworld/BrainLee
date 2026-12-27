#!/usr/bin/env python3
import argparse,csv,gzip,json,os,hashlib
from pathlib import Path
import psycopg
CSV_FIELDS=["op","table","stock_code","year","quarter","is_annual","report_type","field","row_id","before","after","evidence_json","source_job"]
TARGETS={("088350","revenue"),("102940","total_assets"),("102940","total_equity"),("047560","revenue"),("039340","revenue"),("036690","revenue"),("000300","revenue"),("094360","revenue")}
def rows(path): return json.load(gzip.open(path,"rt",encoding="utf-8")) if path.exists() else []
def pick(raw,field):
    ids={"total_assets":{"ifrs-full_Assets"},"total_equity":{"ifrs-full_Equity"}}.get(field,{"ifrs-full_Revenue","dart_Revenue"}); names={"매출액","영업수익"}
    for r in raw:
        if r.get("account_id") in ids:
            v=r.get("thstrm_amount") if field=="revenue" else r.get("thstrm") or r.get("thstrm_amount")
            if v not in (None,"","-"): return float(str(v).replace(",","")),r.get("account_id"),r.get("account_nm")
    if field=="revenue":
        for r in raw:
            if r.get("account_nm") in names or (r.get("account_id")=="-표준계정코드 미사용-" and r.get("account_nm")=="매출액"):
                v=r.get("thstrm_amount")
                if v not in (None,"","-"): return float(str(v).replace(",","")),r.get("account_id"),r.get("account_nm")
    return None,None,None
def fetch_missing(code,basis,raw_root,audit):
    path=Path(raw_root)/code/f"2026_3_{basis}.json.gz"
    if path.exists(): return path
    import config
    import api_rate_limiter
    api_rate_limiter._STATE_FILE=Path(audit).parent/"api_quota_state.json"; api_rate_limiter._STATE_LOCK_FILE=Path(str(api_rate_limiter._STATE_FILE)+".lock")
    api_limiter=api_rate_limiter.api_limiter
    corp_path=Path(os.getenv("DART_CORP_CODES",Path(__file__).resolve().parents[2]/"data_cache/dart_corp_codes.json")); corp=json.loads(corp_path.read_text())[code]
    names=("DART_API_KEY","DART_API_KEY3","DART_API_KEY4","DART_API_KEY2"); keys=[(n,getattr(config,n,None) or os.getenv(n)) for n in names]; keys=[x for x in keys if x[1]]
    if not keys: raise RuntimeError("no DART API key configured")
    key_name,key=keys[0]; resp=api_limiter.get("DART","https://opendart.fss.or.kr/api/fnlttSinglAcntAll.json",params={"crtfc_key":key,"corp_code":corp,"bsns_year":"2026","reprt_code":"11014","fs_div":basis},timeout=30,caller="build_q3fetch1",quota_key=key_name); payload=resp.json()
    rec={"stock_code":code,"basis":basis,"http_status":resp.status_code,"dart_status":payload.get("status"),"message":payload.get("message"),"db_writes":0}; Path(audit).open("a",encoding="utf-8").write(json.dumps(rec,ensure_ascii=False)+"\n")
    if str(payload.get("status"))!="000": return path
    blob=json.dumps(payload.get("list") or [],ensure_ascii=False,separators=(",",":")).encode(); path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(gzip.compress(blob)); rec.update(status="SAVED",raw_path=str(path),sha256=hashlib.sha256(blob).hexdigest(),row_count=len(payload.get("list") or [])); Path(audit).open("a",encoding="utf-8").write(json.dumps(rec,ensure_ascii=False)+"\n"); return path
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--input",required=True); ap.add_argument("--outdir",required=True); ap.add_argument("--raw-root",required=True); ap.add_argument("--dsn",required=True); a=ap.parse_args(); out=Path(a.outdir); out.mkdir(parents=True,exist_ok=True); text=Path(a.input).read_text(); parsed=json.loads(text) if text.lstrip().startswith("[") else [json.loads(x) for x in text.splitlines()]; src=[r for r in parsed if r.get("status")=="needs_fetch"]; assert {(r["stock_code"],r["field"]) for r in src}==TARGETS
    conn=psycopg.connect(a.dsn.replace("+psycopg",""),options="-c default_transaction_read_only=on"); result=[]
    with conn,conn.cursor() as cur:
      for s in src:
        code,field=s["stock_code"],s["field"]; basis="CFS"; path=Path(a.raw_root)/code/f"2026_3_{basis}.json.gz"; path=fetch_missing(code,basis,a.raw_root,out/"dart_fetch_audit.jsonl") if not path.exists() else path; value,account,name=pick(rows(path),field)
        if value is None and field=="revenue": basis="OFS"; path=Path(a.raw_root)/code/f"2026_3_{basis}.json.gz"; path=fetch_missing(code,basis,a.raw_root,out/"dart_fetch_audit.jsonl") if not path.exists() else path; value,account,name=pick(rows(path),field)
        cur.execute("SELECT id, report_type, "+field+" FROM public.financial_data WHERE stock_code=%s AND year=2026 AND quarter=3 AND is_annual=false AND upper(report_type)=upper(%s)",(code,basis)); db=cur.fetchone(); result.append({**s,"basis":basis,"raw_path":str(path),"account_id":account,"account_nm":name,"raw_value":value,"row_id":db[0] if db else "","pg_value":db[2] if db else None,"status":"filled" if value is not None else "still_unavailable","dart_status":"ACCOUNT_FOUND" if value is not None else ("FETCHED_ACCOUNT_UNAVAILABLE" if path.exists() else "DART_UNAVAILABLE")})
    fills=[r for r in result if r["status"]=="filled"]
    for fn,rs in (("q3fetch1_null_fill.csv",[r for r in fills if r["row_id"]]),("q3fetch1_absent_rows.csv",[r for r in fills if not r["row_id"]])):
      with (out/fn).open("w",newline="") as f:
        w=csv.DictWriter(f,fieldnames=CSV_FIELDS); w.writeheader()
        for r in rs: w.writerow({"op":"UPDATE_NULL_ONLY" if r["row_id"] else "INSERT","table":"financial_data","stock_code":r["stock_code"],"year":2026,"quarter":3,"is_annual":"false","report_type":r["basis"],"field":r["field"],"row_id":r["row_id"],"before":"","after":r["raw_value"],"evidence_json":json.dumps({k:r[k] for k in ("raw_path","account_id","account_nm","raw_value","basis")},sort_keys=True),"source_job":"Q3FETCH1"})
    (out/"q3fetch1_results.json").write_text(json.dumps(result,indent=2)); print(json.dumps({"cells":len(result),"filled":len(fills),"still_unavailable":len(result)-len(fills),"db_writes":0}))
if __name__=="__main__": main()
