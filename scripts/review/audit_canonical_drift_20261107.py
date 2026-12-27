#!/usr/bin/env python3
import json,re,sys
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
APPROVALS=('agent_consensus_20261106_total_shares_zero_20261106_v2b','agent_consensus_20261106_eps_zero_20261106_v1b','agent_consensus_20261106_eps_multi_sign_20261107_v2b','agent_consensus_20261107_ofs_q4_annual_fix','agent_consensus_20261107_ofs_q4_annual_v3','user_approved_20261030_q2_fix84')
FIELDS={'financial_data':('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity','total_shares','eps'),'cash_flow_data':('operating_cf','investing_cf','financing_cf','capex','capex_q','depreciation','depreciation_q')}
def num(x):
 try:return float(x)
 except:return None
def main():
 c=connect_primary_db(readonly=True,timeout=900); refs=[]; params=[]
 for a in APPROVALS: refs.append('source LIKE %s');params.append('%'+a+'%')
 logs=c.execute('SELECT table_name,scope,source,run_id FROM data_fix_log WHERE ('+' OR '.join(refs)+')',params).fetchall()
 touched=[]
 for table,scope,source,run in logs:
  if table not in FIELDS:continue
  m=re.search(r'id=(\d+)',str(scope)) or re.search(r'/id=(\d+)',str(scope))
  if not m:
   m=re.search(r'/([0-9]+)/[^/]+$',str(scope))
  if not m:continue
  rid=int(m.group(1)); field=next((f for f in FIELDS[table] if f in str(scope)),None)
  if field:touched.append({'table':table,'row_id':rid,'field':field,'run_id':run,'source':source})
 unique={(x['table'],x['row_id'],x['field']):x for x in touched}; comparisons=[]
 canon_fields={t:{str(x[0]) for x in c.execute("SELECT column_name FROM information_schema.columns WHERE table_name=%s",(t,)).fetchall()} for t in ('canonical_financial_data','canonical_cashflow_data')}
 for (table,rid,field),meta in unique.items():
  row=c.execute(f'SELECT {field},stock_code,year,quarter,report_type FROM {table} WHERE id=%s',(rid,)).fetchone()
  if not row:continue
  canon='canonical_financial_data' if table=='financial_data' else 'canonical_cashflow_data'
  if field not in canon_fields[canon]:
   continue
  cr=c.execute(f'SELECT {field},source_row_id FROM {canon} WHERE source_row_id=%s',(rid,)).fetchall()
  cv=cr[0][0] if len(cr)==1 else None; ov=row[0]; drift=(len(cr)!=1) or (ov is None and cv is not None) or (ov is not None and cv is None) or (ov is not None and cv is not None and abs(float(ov)-float(cv))>2_000_000)
  comparisons.append({**meta,'stock_code':str(row[1]),'year':int(row[2]),'quarter':int(row[3]),'report_type':str(row[4]),'ledger_value':ov,'canonical_value':cv,'canonical_rows':len(cr),'drift':drift})
 all_stats=Counter();
 for table,fields in FIELDS.items():
  canon='canonical_financial_data' if table=='financial_data' else 'canonical_cashflow_data'
  for f in fields:
   if f not in canon_fields['canonical_financial_data' if table=='financial_data' else 'canonical_cashflow_data']: continue
   try:
    n=c.execute(f'SELECT COUNT(*) FROM {table} l JOIN {canon} k ON k.source_row_id=l.id WHERE l.{f} IS NOT NULL AND k.{f} IS NOT NULL AND abs(l.{f}-k.{f})>2000000').fetchone()[0];all_stats[f'{table}.{f}']=int(n)
   except Exception: all_stats[f'{table}.{f}']='query_error'
 out={'artifact':'canonical_drift_audit_20261107','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'tables':['canonical_financial_data','canonical_cashflow_data','canonical_price_history_v','strategy_feature_snapshot'],'approved_refs':APPROVALS,'touched_comparisons':comparisons,'touched_drift_by_approval':dict(Counter(x['source'].split(';')[0] for x in comparisons if x['drift'])),'touched_drift_count':sum(x['drift'] for x in comparisons),'whole_table_drift_by_field':dict(all_stats),'whole_table_drift_by_area':{'financial':sum(v for k,v in all_stats.items() if k.startswith('financial_data.') and isinstance(v,int)),'cashflow_capex':sum(v for k,v in all_stats.items() if k.startswith('cash_flow_data.') and isinstance(v,int)),'eps':all_stats.get('financial_data.eps',0),'total_shares':all_stats.get('financial_data.total_shares',0)},'paths':{'writes':['data_write_gate.py:294-350','crud.py:251-257','main.py:673-681'],'reads':['signal_data_gate.py:113-160','scripts/audit_all_page_data_quality.py:213-232','scripts/research/stockeasy_buy_feature_auc.py (canonical read path)'],'scheduled_resync':'No automatic financial/cashflow canonical resync job found; canonical writes occur only on write paths. CANONICAL_WRITE=0 freeze skips writes.'},'plan':{'approval_needed':True,'steps':['select only approved data_fix_log rows','source_row_id/key and field whitelist','apply_cell_fixes-style before guard and per-cell readback','backup id once, transaction, data_fix_log, post-readback','abort on key mismatch or drift']}}
 (ROOT/'research_outputs/canonical_drift_audit_20261107.json').write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/canonical_drift_audit_20261107.json'),'touched':len(comparisons),'touched_drift':out['touched_drift_count'],'whole_area':out['whole_table_drift_by_area'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
