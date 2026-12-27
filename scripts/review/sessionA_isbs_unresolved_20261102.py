"""Read-only 판정/dry-run for the fixed-denominator IS/BS residual cells."""
from __future__ import annotations

import gzip, json, sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db
import fin_norm, fin_truth

RUN = "field_verif_20261102_222523"
PREV = "field_verif_20261031_064237"
FIELDS = {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"}

def reits(conn):
    return {str(r[0]) for r in conn.execute("""SELECT stock_code FROM stock_collection_config
        WHERE (config_key='fs_quirk:fiscal_period' AND config_value LIKE 'REIT%%')
           OR (config_key='entity_category' AND config_value='reit')
        UNION SELECT stock_code FROM stock_universe WHERE stock_name LIKE '%%리츠%%'""").fetchall()}

def raw_meta(code, year, quarter, fs, field):
    q = 0 if quarter in (0, 4) else quarter
    by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(q))
    path = fin_norm.RAW_DART / str(code) / f"{by}_{bq}_{fs}.json.gz"
    if not path.exists():
        return {"value": fin_norm.raw(str(code), int(year), int(q), fs, field), "rcept_no": None, "path": str(path), "exists": False}
    try:
        rows = json.loads(gzip.decompress(path.read_bytes()))
    except Exception:
        rows = []
    return {"value": fin_norm.raw(str(code), int(year), int(q), fs, field),
            "rcept_no": next((x.get("rcept_no") for x in rows if x.get("rcept_no")), None),
            "path": str(path), "exists": True}

def expected(code, year, quarter, fs, field):
    kind = fin_truth.financial_column_kind({"quarter": quarter, "is_annual": quarter in (0, None)}, field)
    if year >= 2023:
        value = fin_truth.expected_financial_fnguide_basis(code, year, quarter, fs, field, kind)
    else:
        value = fin_truth.expected_financial_restated_krw(code, year, quarter, fs, field, kind)
    return kind, value

def close(a, b, tol=2_000_000):
    return a is not None and b is not None and abs(float(a)-float(b)) <= tol

def main():
    conn = connect_primary_db()
    excluded = reits(conn)
    rows = conn.execute("""WITH reit AS (
        SELECT stock_code FROM stock_collection_config
        WHERE (config_key='fs_quirk:fiscal_period' AND config_value LIKE 'REIT%%')
           OR (config_key='entity_category' AND config_value='reit')
        UNION SELECT stock_code FROM stock_universe WHERE stock_name LIKE '%%리츠%%')
        SELECT v.stock_code,v.year,v.quarter,v.report_type,v.field,v.db_value,v.fnguide_value,v.naver_value,v.status,v.cause
        FROM financial_field_baseline b JOIN financial_field_verification v
          USING(stock_code,year,quarter,report_type,field)
        WHERE b.baseline_id='B20261009' AND b.field IN ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')
          AND v.run_id=%s AND v.status NOT LIKE '확정%%' AND v.stock_code NOT IN (SELECT stock_code FROM reit)
        ORDER BY v.stock_code,v.year,v.quarter,v.report_type,v.field""", (RUN,)).fetchall()
    prior = {(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])): str(r[5]) for r in conn.execute("""SELECT stock_code,year,quarter,report_type,field,status
        FROM financial_field_verification_history WHERE run_id=%s""", (PREV,)).fetchall()}
    out=[]; corrections=[]; exceptions=[]; counts=Counter(); drop22=[]
    for r in rows:
        code,y,q,fs,field,db,fg,nav,status,cause = r
        code=str(code); y=int(y); q=int(q); fs=str(fs); field=str(field)
        kind, exp = expected(code,y,q,fs,field)
        raw = raw_meta(code,y,q,fs,field)
        ccy = fin_truth.source_currency(code,y,0 if q in (0,4) else q,fs)
        tol = max(2_000_000, abs(float(exp))*0.01) if exp is not None else 2_000_000
        if exp is None:
            verdict, reason = "④ 판단 불가", "EXPECTED_NONE"
        elif db is None:
            verdict, reason = "④ 판단 불가", "DB_NULL"
        elif close(db, exp, tol):
            verdict, reason = "② 설명된 예외", "DB_EXPECTED_MATCH"
        elif fg is not None and close(exp, fg, tol):
            verdict, reason = "① DB 오류", "DB_DIFF_FNGUIDE_EXPECTED_MATCH"
        elif ccy not in (None,"KRW") and fg is not None and close(db, fg, max(2_000_000,abs(float(fg))*0.005)):
            verdict, reason = "③ 외부값 오류·비교 불가", "FX_POLICY_KEEP_FNGUIDE"
        elif raw.get("value") is not None and close(db, raw.get("value"), max(1,abs(float(raw["value"]))*0.001)) and ccy not in (None,"KRW"):
            verdict, reason = "① DB 오류", "RAW_CURRENCY_UNCONVERTED"
        else:
            verdict, reason = "④ 판단 불가", "NO_CONVERGENT_SOURCE"
        key=(code,y,q,fs,field)
        if prior.get(key,"").startswith("확정") and not status.startswith("확정"):
            drop22.append({"stock_code":code,"year":y,"quarter":q,"report_type":fs,"field":field,"previous_status":prior[key],"current_status":status})
        rec={"stock_code":code,"year":y,"quarter":q,"report_type":fs,"field":field,"db_value":db,"fnguide_value":fg,"naver_value":nav,
             "difference_db_expected": None if exp is None or db is None else float(db)-float(exp),"current_status":status,
             "kind":kind,"currency":ccy,"raw_value":raw.get("value"),"dart_rcept_no":raw.get("rcept_no"),"raw_path":raw.get("path"),
             "verdict":verdict,"reason_code":reason,"evidence":{"expected_value":exp,"cause":cause}}
        out.append(rec); counts[verdict]+=1
        if verdict == "① DB 오류" and key not in {(x["stock_code"],x["year"],x["quarter"],x["report_type"],x["field"]) for x in drop22}:
            corrections.append({"table":"financial_data","stock_code":code,"year":y,"quarter":q,"report_type":fs,"field":field,"old_value":db,"new_value":exp,"dart_rcept_no":raw.get("rcept_no"),"dry_run":"planned"})
        if verdict == "② 설명된 예외": exceptions.append({"key":key,"reason_code":reason,"dry_run":"register_exception"})
    data_fix_log_dry_run=[dict(x, table_name=x["table"], source="sessionA_isbs_unresolved_20261102", run_id="sessionA_isbs_unresolved_20261102_dryrun", approval_ref=None) for x in corrections]
    result={"mode":"read_only_dry_run","db_writes":0,"run_id":RUN,"baseline_id":"B20261009","rows":out,
            "summary":{"cells":len(out),"verdict_counts":dict(counts),"correction_cells":len(corrections),"exception_cells":len(exceptions),"drop_22_cells":len(drop22)},
            "corrections_dry_run":corrections,"data_fix_log_dry_run":data_fix_log_dry_run,"exceptions_dry_run":exceptions,"drop_22_list":drop22,
            "notes":["정정·예외 등록은 dry-run만 수행", "10-31 대비 확정→비확정 칸은 세션F 원인 규명 대상으로 정정 목록에서 제외"]}
    path=ROOT/'research_outputs/sessionA_isbs_unresolved_188_20261102.json'; path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result['summary'],ensure_ascii=False))
    conn.close()

if __name__=='__main__': main()
