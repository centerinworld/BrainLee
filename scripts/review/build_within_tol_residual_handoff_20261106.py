#!/usr/bin/env python3
import json
from pathlib import Path
from collections import defaultdict
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT)); from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/within_tol_residual_handoff_20261106.json'; KPI=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json'; DA=ROOT/'research_outputs/sessionC_da_fnguide_residual_20261106.json'
def main():
 d=json.load(open(KPI)); c=connect_primary_db(readonly=True,timeout=900); areas={}; owners={'손익·재무상태':'A','현금흐름':'C','CapEx':'B','감가상각':'C'}
 for area,s in d['areas'].items():
  tol=[r for r in s['keys'] if r.get('db_value') is not None and r.get('fnguide_value') is not None and abs(float(r['db_value'])-float(r['fnguide_value']))<=max(2_000_000,abs(float(r['fnguide_value']))*.005)]
  reg=[]; rem=[]
  for r in tol:
   q=c.execute('select reason_code from financial_field_exception where stock_code=%s and year=%s and quarter=%s and report_type=%s and field=%s',(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'])).fetchone(); (reg if q else rem).append(r)
  areas[area]={'owner':owners[area],'total':len(tol),'already_registered':len(reg),'remaining':len(rem),'registered_keys':reg,'remaining_keys':rem,'criterion':'DB/FnGuide abs diff <= max(2,000,000, 0.5%) only for handoff; KPI confirmation remains absolute 2,000,000.'}
 da=json.load(open(DA)); out={'read_only':True,'policy_decision':{'kpi_tolerance_20261106_v1':'REJECTED','close_fg':'absolute 2,000,000 only','half_percent_not_confirmation':'discarded; no code or KPI application'},'source_kpi_run':d.get('run_id'),'handoff':areas,'da_open_items':{'run_id':da.get('kpi_run'),'counts':da.get('counts'),'evidence_queries':{'stale_snapshot':'SELECT unresolved D&A keys LEFT JOIN financial_source_snapshot ON stock/year/quarter/fs; latest fetched_at older than 30 days','yt_component_missing':'For depreciation_amortization, require snapshot depreciation_q for every Q1..Qn','protected_data_source':'SELECT data_source FROM cash_flow_data/financial_data WHERE source contains restated_q/q2_fix84/fnguide_direct'},'recollection_target':'stale_snapshot; expected days at 125 stocks/day = ceil(6682/2 fields/125) ≈ 27 days if counted by cells, or ceil(6682/125)=54 days if each cell requires an independent stock-day fetch','incremental_status':'wait for 00:00 FnGuide collection; then run da_fnguide_incremental.py'},'db_writes':0}; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'handoff':{k:(v['already_registered'],v['remaining']) for k,v in areas.items()}},ensure_ascii=False))
if __name__=='__main__':main()
