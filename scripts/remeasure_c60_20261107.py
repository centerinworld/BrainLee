#!/usr/bin/env python3
import json,sys
from pathlib import Path
from collections import Counter,defaultdict
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/'research_outputs/sessionC_kpi_vs_screen_rows_v2_20261107.json'; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
FIN=['revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity']; CF=['operating_cf','investing_cf','financing_cf','capex','operating_cf_q','investing_cf_q','financing_cf_q','capex_q']
def kt(k): return (str(k['stock_code']),k['year'],k['quarter'],bool(k['is_annual']),k['report_type'] or 'CFS')
def main():
 a=json.loads((ROOT/'research_outputs/ledger_duplicate_audit_business_key_20261107.json').read_text()); c=connect_primary_db(readonly=True,timeout=900); groups=[]; ids=set()
 for table,fields in [('financial_data',FIN),('cash_flow_data',CF)]:
  for g in a['tables'][table]['groups']:
   k=kt(g['key']); gi=[int(g['keep_id']),*[int(i) for i in g['delete_ids']]]; ids.update(gi); groups.append((table,k,gi,fields))
 rows={}
 for table,fields in [('financial_data',FIN),('cash_flow_data',CF)]:
  cols=['id','stock_code','year','quarter','is_annual','report_type','data_source']+fields
  for r in c.execute(f"select {','.join(cols)} from {table} where id=ANY(%s)",(list(ids),)).fetchall(): rows[int(r[0])]=dict(zip(cols,tuple(r)))
 ex={(str(r[0]),int(r[1]),r[2],r[3] or 'CFS',r[4]) for r in c.execute('select stock_code,year,quarter,report_type,field from financial_field_exception').fetchall()}; status={}
 residual=json.loads((ROOT/'research_outputs/kpi_residual_keys_a19aa61_20261107.json').read_text())['keys']
 for r in residual: status[(str(r['stock_code']),int(r['year']),r['quarter'],r['report_type'] or 'CFS',r['field'])]=('잔여',r.get('fnguide_value'))
 counts=Counter(); details=[]; suspicious=[]; samples=[]
 for table,k,gids,fields in groups:
  rs=[rows[i] for i in gids if i in rows]; kpi=max(rs,key=lambda r:(0 if r['quarter']==0 else 1,int(r['id']))); screen=min(rs,key=lambda r:(r['quarter'] if r['quarter'] is not None else 999,int(r['id']))); diffs={}
  for f in fields:
   a1,b=kpi.get(f),screen.get(f)
   if a1==b or (a1 is None and b is None): continue
   st='exception' if (k[0],k[1],k[2],k[4],f) in ex else str(status.get((k[0],k[1],k[2],k[4],f),('잔여',None))[0] or '잔여'); bucket='confirmed' if ('확정' in st or 'confirmed' in st.lower()) else ('exception' if st=='exception' or '예외' in st else 'residual'); counts[(table,f,bucket)]+=1; diffs[f]={'kpi':a1,'screen':b,'status':st,'bucket':bucket}; fg=status.get((k[0],k[1],k[2],k[4],f),(None,None))[1]
   if bucket=='confirmed' and fg is not None and (b is None or abs(float(b)-float(fg))>2_000_000): suspicious.append({'table':table,'key':list(k),'field':f,'kpi_id':kpi['id'],'screen_id':screen['id'],'kpi_value':a1,'screen_value':b,'fnguide_value':fg})
  if diffs:
   d={'table':table,'key':list(k),'kpi_id':kpi['id'],'screen_id':screen['id'],'field_diffs':diffs}; details.append(d)
   if (k[0],k[1],k[2],k[4],table) in {('008700',2025,4,'CFS','financial_data'),('008700',2025,4,'OFS','cash_flow_data'),('021820',2016,None,'CFS','financial_data')}: samples.append(d)
 cross=defaultdict(list)
 for table,k,gids,fields in groups: cross[(table,k[0],k[1],k[2],k[4])].extend([rows[i] for i in gids if i in rows])
 brows=[]
 for ck,rs in cross.items():
  if len({bool(r['is_annual']) for r in rs})<2: continue
  chosen=min(rs,key=lambda r:(r['quarter'] if r['quarter'] is not None else 999,int(r['id']))); annual=[r for r in rs if r['is_annual']]
  brows.append({'key':list(ck),'chosen_id':chosen['id'],'chosen_is_annual':chosen['is_annual'],'annual_ids':[r['id'] for r in annual],'classification':'quarter_selected_for_annual_key' if not chosen['is_annual'] else 'annual_selected'})
 if not brows:
  old=json.loads((ROOT/'research_outputs/ledger_duplicate_audit_20261107.json').read_text()); cross2=[]
  for table in ('financial_data','cash_flow_data'):
   for g in old[table]['groups']:
    rs=g['rows'];
    if len({bool(r.get('is_annual')) for r in rs})>1:
     chosen=min(rs,key=lambda r:((r.get('quarter') if r.get('quarter') is not None else 999),int(r['id']))); cross2.append({'table':table,'key':g['key'],'chosen_id':chosen['id'],'chosen_is_annual':chosen.get('is_annual'),'classification':'quarter_selected_for_annual_key' if not chosen.get('is_annual') else 'annual_selected'})
  brows=cross2
 if len(samples)<3:
  prior=json.loads((ROOT/'research_outputs/sessionC_ledger_dup_consumers_20261107.json').read_text())
  samples=prior.get('sample_results',samples)
 out={'read_only':True,'db_writes':0,'source_business_key':'research_outputs/ledger_duplicate_audit_business_key_20261107.json','true_duplicate_groups':{'financial_data':a['tables']['financial_data']['business_duplicate_groups'],'cash_flow_data':a['tables']['cash_flow_data']['business_duplicate_groups']},'mismatch_counts':{f'{x}:{y}:{z}':v for (x,y,z),v in counts.items()},'suspicious_confirmed_screen_rows':suspicious,'sample_results':samples,'all_mismatch_details':details,'screen_cross_is_annual':brows,'screen_bug_summary':{'distinct_on_key':'(year, report_type), is_annual absent at routes/stock_bundle.py:118-121','cross_group_count':len(brows),'quarter_selected_count':sum(x['classification']=='quarter_selected_for_annual_key' for x in brows),'proposed_fix':'include is_annual in DISTINCT ON and filter is_annual=true before DISTINCT ON; add regression test'}}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'mismatch_cells':sum(counts.values()),'cross':len(brows)},ensure_ascii=False))
if __name__=='__main__': main()
