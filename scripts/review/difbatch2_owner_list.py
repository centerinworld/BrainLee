#!/usr/bin/env python3
"""Re-derive applyable DIFBATCH2 rows from DIFBATCH1 with raw evidence."""
import argparse, csv, gzip, json, random, sys
from collections import Counter
from pathlib import Path

FIELDS = {"revenue": "ifrs-full_Revenue", "operating_profit": ("dart_OperatingIncomeLoss", "ifrs-full_ProfitLossFromOperatingActivities"), "net_income": "ifrs-full_ProfitLoss", "total_assets": "ifrs-full_Assets", "total_liabilities": "ifrs-full_Liabilities"}
PARENT_NI = "ifrs-full_ProfitLossAttributableToOwnersOfParent"
CONTINUING_PARENT_NI = "ifrs-full_IncomeFromContinuingOperationsAttributableToOwnersOfParent"
FLOW = {"revenue", "operating_profit", "net_income"}
OUT = ["op","table","stock_code","year","quarter","is_annual","report_type","field","row_id","before","after","evidence_json","source_job"]

def n(x):
    try: return None if x in (None, "", "null") else float(x)
    except (TypeError, ValueError): return None

def load(p):
    try: return json.load(gzip.open(p, "rt", encoding="utf-8"))
    except (OSError, ValueError): return []

def q4_paths(raw_root, code, year, basis):
    annual = Path(raw_root) / f"{code}/{year}_0_{basis}.json.gz"
    q4 = Path(raw_root) / f"{code}/{year}_4_{basis}.json.gz"
    return (annual if annual.exists() else q4), Path(raw_root) / f"{code}/{year}_3_{basis}.json.gz"

def q4_value(field, annual, prior):
    amount = n(annual.get("thstrm_amount"))
    if field in FLOW:
        prior_amount = n(prior.get("thstrm_add_amount") or prior.get("thstrm_amount"))
        return None if amount is None or prior_amount is None else amount - prior_amount
    return amount

def _is_comprehensive(row):
    return "ComprehensiveIncome" in str(row.get("account_id", "")) or "포괄" in str(row.get("account_nm", ""))

def _ni_concept(row):
    return "parent" if row.get("account_id") == PARENT_NI or any(x in str(row.get("account_nm", "")) for x in ("소유주지분순이익", "소유주지분당기순이익", "지배기업의 소유주지분", "지배기업의 소유주")) else "profit_loss" if row.get("account_id") == "ifrs-full_ProfitLoss" or "당기순이익" in str(row.get("account_nm", "")) else None

def _pick_profit_loss(rows):
    hits = [r for r in rows if r.get("account_id") == "ifrs-full_ProfitLoss" and not _is_comprehensive(r) and r.get("sj_div") in {"IS", "CIS", None, ""} and str(r.get("currency", "KRW")).upper() == "KRW"]
    return hits[0] if len(hits) == 1 else None

def _ni_rows(rows, amount_key="thstrm_amount"):
    statement = {"IS", "CIS", None, ""}
    eligible = [r for r in rows if r.get("sj_div") in statement and not _is_comprehensive(r) and str(r.get("currency", "KRW")).upper() == "KRW"]
    exact = [r for r in eligible if r.get("account_id") == PARENT_NI]
    if exact: return exact
    continuing = [r for r in eligible if r.get("account_id") == CONTINUING_PARENT_NI]
    if continuing: return continuing
    total = next((r for r in eligible if r.get("account_id") == "ifrs-full_ProfitLoss"), None)
    custom = [r for r in eligible if r.get("account_id") == "-표준계정코드 미사용-" and "지배" in str(r.get("account_nm", "")) and "비지배" not in str(r.get("account_nm", ""))]
    nci = [r for r in eligible if "비지배" in str(r.get("account_nm", ""))]
    if total and custom:
        try:
            target = float(total[amount_key])
            for parent in custom:
                if any(abs(float(parent[amount_key]) + float(child[amount_key]) - target) <= 2_000_000 for child in nci):
                    return [parent]
        except (KeyError, TypeError, ValueError): pass
    if not total and custom:
        return [custom[0]]
    return [total] if total else []

def pick(rows, field, quarter, amount_key="thstrm_amount"):
    aid = FIELDS[field]
    ids = aid if isinstance(aid, tuple) else (aid,)
    hits = [r for r in rows if r.get("account_id") in ids and str(r.get("currency", "KRW")).upper() == "KRW"]
    if field == "operating_profit":
        by_id = {r.get("account_id"): r for r in hits}
        if len(by_id) == 2:
            values = {n(r.get(amount_key)) for r in by_id.values()}
            if len(values) != 1:
                return None, "raw_line_ambiguous"
            hits = [by_id["dart_OperatingIncomeLoss"]]
    if field == "net_income":
        hits = [r for r in hits if not _is_comprehensive(r)]
        statement = {"IS", "CIS"}
        parent = _ni_rows(rows, amount_key)
        if parent: hits = parent
    hits = [r for r in hits if r.get("sj_div") != "SCE"]
    if len(hits) != 1: return None, "raw_line_ambiguous" if hits else "raw_line_missing"
    return hits[0], None

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--input", type=Path, required=True); ap.add_argument("--raw-root", type=Path, required=True); ap.add_argument("--out", type=Path, required=True); ap.add_argument("--dropped", type=Path, required=True); ap.add_argument("--traces", type=Path, required=True); ap.add_argument("--summary", type=Path, required=True); ap.add_argument("--audit", type=Path, help="write deterministic candidate/non-candidate review samples")
    a = ap.parse_args(); sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from db_compat import connect_primary_db
    src = [r for r in csv.DictReader(a.input.open(encoding="utf-8")) if r["field"] != "total_equity"]
    with connect_primary_db(readonly=True, timeout=120) as c:
        db = {(str(r[5]),int(r[1]),int(r[2]),bool(r[3]),str(r[4])): r for r in c.execute("SELECT id,year,quarter,is_annual,report_type,stock_code,revenue,operating_profit,net_income,total_assets,total_liabilities FROM financial_data WHERE quarter IS NOT NULL AND report_type IS NOT NULL").fetchall()}
        ext = {(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])): r[5] for r in c.execute("SELECT stock_code,year,quarter,report_type,field,fnguide_value FROM financial_field_verification").fetchall()}
    col = {"revenue":6,"operating_profit":7,"net_income":8,"total_assets":9,"total_liabilities":10}; kept=[]; dropped=[]; reasons=Counter(); traces=[]
    for r in src:
        code,y,q,fs,f = r["stock_code"],int(r["year"]),int(r["quarter"]),r["report_type"],r["field"]
        key=(code,y,q,False,fs); row=db.get(key); fg=ext.get((code,y,q,fs,f)); raw_path=Path(json.loads(r["evidence_json"]).get("raw_path", a.raw_root/f"{code}/{y}_{q}_{fs}.json.gz"))
        prior_path = None
        if q == 4: raw_path, prior_path = q4_paths(a.raw_root, code, y, fs)
        period_rows=load(raw_path); line, why=pick(period_rows,f,q)
        after=n(r["after"]); before=n(r["before"]); current=n(row[col[f]]) if row else None
        if not row: why="db_row_missing"
        elif current is None or abs(current-before)>0.5: why="before_mismatch"
        selected=[]; calc=None
        if line:
            selected=[line]
            if f in FLOW and q == 4:
                annual=period_rows; prior=load(prior_path)
                al,_=pick(annual,f,0, "thstrm_amount"); pl,_=pick(prior,f,3, "thstrm_add_amount")
                if al and pl: calc=q4_value(f, al, pl); selected=[al,pl]
                else: why="q4_source_missing"
            else: calc=n(line.get("thstrm_amount"))
        if why is None and calc is None: why="raw_amount_missing"
        if why is None and calc is not None and after is not None and abs(calc-after)>2_000_000: why="recomputed_after_mismatch"
        if why is None and line and line.get("sj_div")=="SCE": why="sce_line"
        if why is None and calc is not None and fg is not None and abs(calc-fg)>2_000_000: why="external_mismatch"
        ratio = None if before in (None,0) or calc is None else calc/before
        if why is None and before not in (None, 0) and calc is not None and before * calc < 0: why="sign_flip"
        if why is None and calc is not None and before is not None and abs(calc-before) <= 2_000_000: why="no_op"
        if why is None and fg is None and (ratio is None or not (0.5 <= ratio <= 2)): why="ratio_outside_0_5_2"
        ev={"raw_path":str(raw_path),"basis":fs,"currency":"KRW","selected_lines":[{k:x.get(k) for k in ("sj_div","account_id","account_nm","amount","thstrm_amount","thstrm_add_amount","currency","rcept_no")} for x in selected],"external_value":fg,"derived_after":calc,"ratio":ratio,"rule":"Q4 annual minus Q3 cumulative; Q1-Q3 thstrm_amount; balance thstrm_amount"}
        rec={"cell":r,"evidence":ev,"reason":why}
        if why is None:
            kept.append({"op":"UPDATE_GUARDED","table":"financial_data","stock_code":code,"year":y,"quarter":q,"is_annual":"false","report_type":fs,"field":f,"row_id":row[0],"before":r["before"],"after":calc,"evidence_json":json.dumps(ev,ensure_ascii=False),"source_job":"DIFBATCH2"})
        else: dropped.append({**rec}); reasons[why]+=1
        if len(traces)<20 and (why is None or len(traces)<5): traces.append(rec)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    with a.out.open("w",newline="",encoding="utf-8") as f: w=csv.DictWriter(f,fieldnames=OUT); w.writeheader(); w.writerows(kept)
    a.dropped.write_text(json.dumps(dropped,ensure_ascii=False,indent=2),encoding="utf-8"); a.traces.write_text(json.dumps(traces,ensure_ascii=False,indent=2),encoding="utf-8")
    if a.audit:
        rng=random.Random(20261205)
        candidates=rng.sample(kept, min(8, len(kept)))
        non_candidates=rng.sample(dropped, min(5, len(dropped)))
        a.audit.write_text(json.dumps({"seed":20261205,"candidate_recomputations":candidates,"non_candidate_classifications":non_candidates},ensure_ascii=False,indent=2),encoding="utf-8")
    a.summary.write_text(json.dumps({"population":len(src),"kept":len(kept),"dropped":len(dropped),"reason_counts":reasons,"traces":len(traces),"db_writes":0},ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"population":len(src),"kept":len(kept),"dropped":len(dropped),"reason_counts":reasons,"traces":len(traces),"db_writes":0},ensure_ascii=False))
if __name__ == "__main__": main()
