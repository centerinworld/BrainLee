#!/usr/bin/env python3
import json,hashlib
from collections import Counter
from pathlib import Path
from datetime import datetime,timezone
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT)); from db_compat import connect_primary_db
OUT=ROOT/'research_outputs/sessionC_da_fnguide_residual_20261106.json'; KPI=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_after_dedup.json'; TOL=2_000_000
def main():
 k=json.load(open(KPI)); keys=k['areas']['감가상각']['keys']; c=connect_primary_db(readonly=True,timeout=900)
 snaps=c.execute("select stock_code,year,quarter,report_type,raw_data_json,fetched_at from financial_source_snapshot where data_source='fnguide' and raw_data_json is not null").fetchall(); sm={}
 for r in snaps:
  key=(r[0],int(r[1]),int(r[2]),r[3]); sm[key]=(json.loads(r[4]),r[5]) if key not in sm or str(r[5])>str(sm[key][1]) else sm[key]
 rows=[]
 for x in keys:
  f=x.get('field'); table='cash_flow_data' if f=='depreciation' else 'financial_data'; col='depreciation' if f=='depreciation' else 'depreciation_amortization'; z=c.execute(f"select id,{col},data_source from {table} where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1",(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone(); s=sm.get((x['stock_code'],x['year'],x['quarter'],x['report_type'])); reason='other'; fg=None; fetched=None; after=None
  if not s: reason='stale_snapshot'
  else:
   obj,fetched=s; fg=obj.get('depreciation_q',obj.get('depreciation_amortization'))
   if fg is None: reason='stale_snapshot'
   elif f=='depreciation_amortization':
    vals=[]
    for q in range(1,int(x['quarter'])+1):
     qz=sm.get((x['stock_code'],x['year'],q,x['report_type']));
     if not qz or qz[0].get('depreciation_q',qz[0].get('depreciation_amortization')) is None: vals=[]; break
     vals.append(float(qz[0].get('depreciation_q',qz[0].get('depreciation_amortization'))))
    after=sum(vals) if vals else None
    if after is None: reason='yt_component_missing'
   else: after=float(fg)
   if after is not None and after<=0: reason='other'
   elif z and z[2] and any(t in z[2] for t in ('restated_q','q2_fix84','fnguide_direct')): reason='protected_data_source'
   elif after is not None and z and abs(float(z[1] or 0)-after)<=max(TOL,abs(after)*.005): reason='within_tolerance_but_unconfirmed'
   elif after is not None: reason='value_differs'
  rows.append({'stock_code':x['stock_code'],'year':x['year'],'quarter':x['quarter'],'report_type':x['report_type'],'field':f,'row_id':z[0] if z else None,'before':z[1] if z else None,'fnguide_value':fg,'after':after,'data_source':z[2] if z else None,'fetched_at':fetched,'reason':reason})
 counts=Counter(r['reason'] for r in rows); assert sum(counts.values())==len(rows); cand=[r for r in rows if r['reason']=='value_differs']; h=hashlib.sha256(json.dumps([(r['row_id'],r['field'],r['before'],r['after']) for r in cand],sort_keys=True).encode()).hexdigest(); out={'read_only':True,'db_writes':0,'kpi_run':k.get('run_id'),'input_unresolved':len(rows),'applied_run_excluded':'da_fnguide_v8s_470d47cc5cad','counts':dict(counts),'candidates':cand,'candidate_hash':h,'incremental_status':'not run; 00:00 priority collection result not present in this run'}; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'input':len(rows),'counts':dict(counts),'candidates':len(cand),'hash':h[:12]},ensure_ascii=False))
if __name__=='__main__':main()
