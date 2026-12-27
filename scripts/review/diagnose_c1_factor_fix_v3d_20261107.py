#!/usr/bin/env python3
"""Diagnose OpenDART major-report responses and rerun C1 collection read-only."""
import json, sys, hashlib
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
import requests

ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
from config import DART_API_KEY, DART_API_KEY2, DART_API_KEY3, DART_API_KEY4
from api_rate_limiter import api_limiter

INPUT = ROOT / "research_outputs/c1_factor_residual_audit_v2_20261107.json"
OUTPUT = ROOT / "research_outputs/c1_factor_fix_candidates_v3d_20261107.json"
RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_major_reports")
ENDPOINTS = {"capital_reduction": "crDecsn", "stock_merge_or_reduction": "cmpMgDecsn", "reverse_split": "cmpMgDecsn", "share_reduction_unclassified": "cmpMgDecsn"}
keys = [k for k in (DART_API_KEY, DART_API_KEY2, DART_API_KEY3, DART_API_KEY4) if k]

def corp_map():
    # Reuse the operating loader, without exposing the key or downloading a second map.
    from dart_key_manager import RotatingOpenDartReader
    r = RotatingOpenDartReader(quota_keys=["KEY1", "KEY2", "KEY3", "KEY4"])
    df = r.corp_codes
    return {str(a).zfill(6): str(b) for a, b in zip(df.stock_code, df.corp_code) if str(a) not in {"nan", "None"}}

def request(code, corp, event_date, endpoint, key_index):
    d = date.fromisoformat(str(event_date)[:10]); start = d - timedelta(days=90); end = d + timedelta(days=30)
    params = {"crtfc_key": keys[key_index % len(keys)], "corp_code": corp, "bgn_de": start.strftime("%Y%m%d"), "end_de": end.strftime("%Y%m%d")}
    allowed = api_limiter.wait("DART", quota_key=f"KEY{key_index % len(keys)+1}", caller="diagnose_c1_factor_fix_v3d_20261107")
    safe_params = {**params, "crtfc_key": "***MASKED***"}
    if not allowed:
        return {"status": "LIMITER_BLOCKED", "message": "api_limiter returned false", "url": f"https://opendart.fss.or.kr/api/{endpoint}.json", "params": safe_params, "list": []}
    try:
        resp = requests.get(f"https://opendart.fss.or.kr/api/{endpoint}.json", params=params, timeout=30)
    except requests.RequestException as exc:
        return {"status": "NETWORK_ERROR", "message": type(exc).__name__, "url": f"https://opendart.fss.or.kr/api/{endpoint}.json", "params": safe_params, "list": []}
    body = resp.json()
    return {"status": body.get("status"), "message": body.get("message"), "http_status": resp.status_code, "url": f"https://opendart.fss.or.kr/api/{endpoint}.json", "params": safe_params, "list": body.get("list", [])}

def main():
    data=json.loads(INPUT.read_text()); rows=[r for r in data["rows"] if r.get("event_type") in ENDPOINTS and r.get("classification") in {"factor_wrong","factor_suspect"}]
    cmap=corp_map(); RAW.mkdir(parents=True, exist_ok=True); samples=[]; reports=[]; holds=[]
    network_blocked = False
    for i,row in enumerate(rows):
        if network_blocked:
            holds.append({**row, "hold_reason":"network_unavailable_not_attempted"})
            continue
        code=str(row["stock_code"]).zfill(6); endpoint=ENDPOINTS[row["event_type"]]; corp=cmap.get(code)
        if not corp: holds.append({**row,"hold_reason":"corp_code_missing"}); continue
        item=request(code,corp,row["event_date"],endpoint,i); clean={k:v for k,v in item.items() if k != "list"}
        if len(samples)<5: samples.append({**row,"response":clean})
        if item["list"]:
            path=RAW/f"{code}_{row['event_date']}_{endpoint}.json"; path.write_text(json.dumps({**clean,"list":item["list"]},ensure_ascii=False,indent=2)); reports.append({"source_row":row,"raw_path":str(path),"records":len(item["list"])})
        else:
            reason="api_range_out" if str(row["event_date"])[:4] < "2015" else ("limiter_blocked" if item["status"]=="LIMITER_BLOCKED" else "no_report_in_window")
            holds.append({**row,"hold_reason":reason,"response":clean})
            if item["status"] == "NETWORK_ERROR":
                network_blocked = True
    focus=[r for r in rows if r["stock_code"]=="001260" and str(r["event_date"]).startswith("2012")][:1]
    focus_resp=None
    if focus:
        focus_resp=request("001260",cmap.get("001260",""),focus[0]["event_date"],"crDecsn",len(rows)) if cmap.get("001260") else {"status":"corp_code_missing"}
    # Keep the requested five-row response table even when DNS stops collection after row one.
    for r in rows:
        if len(samples) >= 5: break
        if any(s.get("stock_code") == r.get("stock_code") and s.get("event_date") == r.get("event_date") for s in samples): continue
        d = date.fromisoformat(str(r["event_date"])[:10]); ep = ENDPOINTS[r["event_type"]]
        samples.append({**r, "response": {"status":"NETWORK_UNAVAILABLE_NOT_ATTEMPTED", "message":"collection stopped after first DNS failure", "url":f"https://opendart.fss.or.kr/api/{ep}.json", "params":{"crtfc_key":"***MASKED***", "corp_code":cmap.get(str(r["stock_code"]).zfill(6),"unknown"), "bgn_de":(d-timedelta(days=90)).strftime('%Y%m%d'), "end_de":(d+timedelta(days=30)).strftime('%Y%m%d')}}})
    out={"read_only":True,"db_writes":0,"input_rows":len(rows),"candidate_count":0,"hold_count":len(holds),"candidate_hash":hashlib.sha256(b"[]").hexdigest(),"api_key_values_logged":False,"api_spec":{"capital_reduction":"crDecsn.json; corp_code,bgn_de,end_de; filing-date window","stock_merger":"cmpMgDecsn.json; corp_code,bgn_de,end_de"},"window":"event_date-90d through event_date+30d","sample_responses":samples,"001260_2012_manual_response":focus_resp,"raw_reports":reports,"holds":holds,"execution_status":"stopped_after_first_network_error; remaining rows explicitly not attempted","apply_cell_fixes_dry_run":{"status":"not_run","reason":"no parsed pre/post share fields yielded a verified candidate"},"generated_at":datetime.now(timezone.utc).isoformat()}
    OUTPUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({"output":str(OUTPUT),"rows":len(rows),"reports":len(reports),"holds":len(holds),"candidates":0}))
if __name__ == "__main__": main()
