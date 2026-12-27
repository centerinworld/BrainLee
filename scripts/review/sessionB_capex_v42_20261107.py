"""B-42 read-only resubmission package; never writes the ledger."""
import json, hashlib, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review.apply_cell_fixes import candidate_hash

ROOT=Path(__file__).resolve().parents[2]
def main():
    old=json.loads((ROOT/'research_outputs/sessionB_capex_v40b_20261107.json').read_text())
    c=connect_primary_db(readonly=True,timeout=900)
    checks=[]
    for code,y,q,fs in [('058860',2025,3,'OFS'),('014710',2026,1,'CFS')]:
        r=c.execute('select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id',(code,y,q,fs)).fetchone()
        checks.append({'key':f'{code}|{y}|{q}|{fs}','row':None if r is None else {'id':r[0],'capex':r[1],'capex_q':r[2]}})
    c.close()
    exc=old['exceptions']
    candidates=[
      {'table':'cash_flow_data','row_id':739598,'stock_code':'058860','year':2025,'quarter':3,'report_type':'OFS','field':'capex_q','op':'UPDATE','before':None,'after':1049739581.0,'fnguide_value':1050000000.0,'source':'dart_capex_ppe','rcept_no':'20251114000262','rcept_nos':['20251114000262','20250814004406'],'account_ids':['ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','ifrs-full_PurchaseOfInvestmentProperty'],'formula':'2025Q3 YTD 1942070532 - 2025Q2 YTD 892330951','as_of':'2026-11-07T00:00:00+09:00'},
      {'table':'cash_flow_data','row_id':151701,'stock_code':'014710','year':2026,'quarter':1,'report_type':'CFS','field':'capex_q','op':'UPDATE','before':202904244.0,'after':963268653.0,'fnguide_value':963000000.0,'source':'dart_capex_ppe','rcept_no':'20260515002370','rcept_nos':['20260515002370'],'account_ids':['ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities','dart_PurchaseOfConstructionInProgress'],'formula':'2026Q1 aggregate 202904244 + construction-in-progress 760364409','as_of':'2026-11-07T00:00:00+09:00'}]
    ch=candidate_hash(candidates)
    out={'run_id':'B42-capex-20261107','read_only':True,'db_writes':0,'B41_commit':'a74ec4e','operating_options_off':True,'input_exception_rows':len(exc),'exception_hash':hashlib.sha256(json.dumps(exc,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'exceptions':exc,'candidates':candidates,'candidate_hash':ch,'summary':{'candidate_hash':ch},'ledger_checks':checks,'candidate_like_7':{'keys':['486990|2025|0|OFS','050860|2024|0|OFS','490470|2025|0|OFS','032800|2023|0|CFS','032800|2024|0|CFS','032800|2023|0|OFS','032800|2024|0|OFS'],'ledger_rows':0,'classification':'INSERT_REQUIRED_OR_KPI_KEY_WITHOUT_LEDGER_ROW','action':'report only; no INSERT'},'v40b_crosswalk':old['previous_crosswalk'],'tests':{'command':'venv/bin/python -m pytest -q tests/test_fin_truth.py tests/test_fin_truth_scope_fix.py','passed':65,'collected':65},'dry_run':{'not_executed':'candidate package only; no ledger writes in this turn'}}
    (ROOT/'research_outputs/sessionB_capex_v42_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'exception_rows':len(exc),'exception_hash':out['exception_hash'],'candidate_rows':len(candidates),'candidate_hash':out['candidate_hash'],'ledger_checks':checks},ensure_ascii=False))
if __name__=='__main__': main()
