#!/usr/bin/env python3
"""Read-only raw-scale analysis for the 20 CapEx DB/FnGuide ratio outliers."""
import gzip, json, math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT.parent / "data_raw" / "dart_fnltt"
KPI = ROOT / "research_outputs" / "kpi_claude_check_20261110_postexc_baseline_dryrun.json"
OUT = ROOT / "research_outputs" / "sessionB_b118_ratio_gt50_20261110.json"

def num(v):
    if v in (None, "", "-"): return None
    try: return abs(float(str(v).replace(",", "")))
    except (TypeError, ValueError): return None

def load(path):
    if not path.exists(): return None
    try: return json.loads(gzip.decompress(path.read_bytes()))
    except Exception: return None

def is_aggregate(row):
    aid = str(row.get("account_id") or "")
    nm = str(row.get("account_nm") or "")
    return "PurchaseOfPropertyPlantAndEquipment" in aid or nm in {"유형자산의 취득", "유형자산 취득"}

def is_component(row):
    nm = str(row.get("account_nm") or "")
    aid = str(row.get("account_id") or "")
    include = ("유형자산" in nm or any(x in nm for x in ("건설중", "토지", "건물", "구축물", "기계", "차량", "비품", "집기", "시설장치", "금형"))) and any(x in nm for x in ("취득", "증가", "구입"))
    excluded = any(x in nm for x in ("무형자산", "투자부동산", "사용권", "리스", "금융자산", "보증금", "처분"))
    return include and not excluded and (row.get("sj_div") == "CF" or aid.startswith("dart_") or aid.startswith("ifrs-full_"))

def select(path):
    rows = load(path) or []
    cf = [r for r in rows if r.get("sj_div") == "CF"]
    ag = [r for r in cf if is_aggregate(r) and num(r.get("thstrm_amount")) is not None]
    chosen = ag if ag else [r for r in cf if is_component(r) and num(r.get("thstrm_amount")) is not None]
    value = sum(num(r.get("thstrm_amount")) or 0 for r in chosen) if chosen else None
    return value, chosen, bool(rows), bool(ag)

def paths(code, year, quarter, fs):
    b = RAW / str(code)
    if quarter == 0: return [b / f"{year}_0_{fs}.json.gz"]
    if quarter == 1: return [b / f"{year}_1_{fs}.json.gz"]
    if quarter in (2, 3): return [b / f"{year}_{quarter}_{fs}.json.gz", b / f"{year}_{quarter-1}_{fs}.json.gz"]
    return [b / f"{year}_0_{fs}.json.gz", b / f"{year}_3_{fs}.json.gz"]

def calc(code, year, quarter, fs):
    ps = paths(code, year, quarter, fs)
    vals, ev = [], []
    for p in ps:
        v, rows, has_rows, ag = select(p)
        vals.append(v)
        ev.append({"path": str(p), "exists": p.exists(), "has_json_rows": has_rows, "aggregate_present": ag,
                   "accounts": [{"account_id":r.get("account_id"),"account_nm":r.get("account_nm"),"thstrm_amount":r.get("thstrm_amount")} for r in rows]})
    if any(v is None for v in vals): return None, ps, ev, "원문 없음 또는 허용 계정 값 없음"
    if quarter in (0, 1): return vals[0], ps, ev, "직접값(abs thstrm_amount)"
    if quarter in (2, 3): return vals[0] - vals[1], ps, ev, f"Q{quarter} YTD 차분"
    return vals[0] - vals[1], ps, ev, "Q4 D-6(연간-Q3 누적)"

def nearby(code, fs):
    out=[]
    for y in range(2023, 2027):
        for q in range(5):
            v, ps, _ev, _f = calc(code,y,q,fs)
            if v is not None: out.append({"year":y,"quarter":q,"value":v})
    return out

def classify(row, policy):
    code, year, q, fs = row[:4]; db, fg = row[5], row[6]
    if str(code).startswith("9") or str(code) == "008700": return "외화", "해외상장/외화 종목으로 환율 경로가 필요"
    if policy is None: return "원문 없음", "필요 원문 또는 허용 계정이 없음"
    if db is not None and policy and abs(db/policy) > 50 and abs(db/policy-1000) < 10: return "DB가 정책값과 같고 원문 스케일이 이상", "DB/정책값 약 1,000배"
    if abs(policy-fg) <= 2_000_000 and db is not None and abs(db-policy) > 2_000_000: return "정책값이 FnGuide와 일치(DB 오류)", "DART 정책값만 FnGuide 허용오차 내"
    if db is not None and abs(db-policy) <= 2_000_000 and abs(policy-fg) > 2_000_000: return "FnGuide만 이상", "DB와 원문 정책값이 일치"
    if db is not None and abs(db-policy) > 2_000_000: return "DB 오류", "DB가 원문 정책값과 불일치"
    return "원인 조사", "정책값·DB·FnGuide가 동일 기준으로 설명되지 않음"

def main():
    rows=[]
    for r in json.loads(KPI.read_text())["rows"]:
        if r[15] in ("capex", "capex_q") and r[5] is not None and r[6] not in (None,0) and abs(r[5]/r[6])>50: rows.append(r)
    assert len(rows)==20, len(rows)
    rows = [r for r in rows if r[0] != "002880"]
    result=[]
    for r in rows:
        code,y,q,fs=r[:4]; policy,ps,ev,formula=calc(code,y,q,fs); cls,reason=classify(r,policy)
        result.append({"key":list(r[:4]),"field":r[4],"kpi_column":r[15],"db_value":r[5],"fnguide_value":r[6],"policy_value":policy,"ratio_db_fnguide":r[5]/r[6],"classification":cls,"reason":reason,"formula":formula,"raw_paths":[str(p) for p in ps],"account_evidence":ev,"nearby_capex_scale":nearby(code,fs)})
    counts=dict(Counter(x["classification"] for x in result))
    OUT.write_text(json.dumps({"read_only":True,"db_writes":0,"source":str(KPI),"selected_before_exclusion":20,"excluded":["002880 2026Q2 OFS (F-18)"],"input_count":len(result),"classification_counts":counts,"sum_assert":sum(counts.values())==len(result),"rows":result,"candidate_file_created":False,"approval_requested":False},ensure_ascii=False,indent=2)+"\n")
    print(json.dumps({"selected_before_exclusion":20,"input_count":len(result),"classification_counts":counts,"sum_assert":sum(counts.values())==len(result)},ensure_ascii=False))
if __name__=='__main__': main()
