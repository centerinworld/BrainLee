#!/usr/bin/env python3
"""900340 fixed-row C13 apply; default is read-only dry-run."""
import argparse,json,subprocess,sys
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
APPROVAL='user_approved_20261026_c13_fx_900340'
TARGET={177703:{'operating_cf':(6800000000,6791163817),'operating_cf_q':(6800000000,6791163817)},454822:{'operating_cf':(97166970,19483807726),'operating_cf_q':(-6702833030,12692643909)}}; CANON={177703:430073,454822:430078}
def plan(c):
 out=[]
 for sid,fs in TARGET.items():
  r=c.execute('SELECT * FROM cash_flow_data WHERE id=?',(sid,)).fetchone(); k=c.execute('SELECT * FROM canonical_cashflow_data WHERE id=?',(CANON[sid],)).fetchone()
  if r is None or k is None: raise RuntimeError('missing fixed target/canonical row')
  rd=dict(r._mapping) if hasattr(r,'_mapping') else dict(zip(r.keys(),r)); kd=dict(k._mapping) if hasattr(k,'_mapping') else dict(zip(k.keys(),k))
  for f,(expected,new) in fs.items():
   if float(rd[f]) not in (float(expected),float(new)): raise RuntimeError(f'DRIFT source={sid} field={f} got={rd[f]} expected={expected}')
   if float(kd[f]) not in (float(expected),float(new)): raise RuntimeError(f'CANONICAL_DRIFT id={CANON[sid]} field={f} got={kd[f]} expected={expected}')
   out.append({'source_id':sid,'canonical_id':CANON[sid],'field':f,'current':rd[f],'canonical_current':kd[f],'new':new})
 return out
def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref',default=''); a=ap.parse_args()
 if a.apply and a.approval_ref!=APPROVAL: raise SystemExit('FAIL-CLOSED: exact approval_ref required')
 c=connect_primary_db(timeout=1800,readonly=not a.apply); p=plan(c); out={'mode':'dry-run' if not a.apply else 'apply','executed_at':datetime.now().astimezone().isoformat(timespec='seconds'),'git_commit':subprocess.check_output(['git','rev-parse','--short=7','HEAD'],cwd=ROOT,text=True).strip(),'git_dirty':bool(subprocess.check_output(['git','status','--porcelain'],cwd=ROOT,text=True).strip()),'plan':p,'approval_ref':APPROVAL,'db_write':a.apply}
 if a.apply:
  run='c13_fx_900340_'+datetime.now().strftime('%Y%m%dT%H%M%S%fZ'); c.execute("SELECT pg_advisory_xact_lock(hashtext('financial_data_write_common'))"); c.execute('CREATE TABLE IF NOT EXISTS c13_fx_900340_backup_20261026 (run_id TEXT, table_name TEXT, row_id BIGINT, field TEXT, old_value DOUBLE PRECISION, new_value DOUBLE PRECISION, fixed_at TEXT)'); now=datetime.now().isoformat(timespec='seconds'); changed=0
  for x in p:
   if float(x['current'])==float(x['new']): continue
   for t,i in (('cash_flow_data',x['source_id']),('canonical_cashflow_data',x['canonical_id'])):
    c.execute('INSERT INTO c13_fx_900340_backup_20261026 VALUES (?,?,?,?,?,?,?)',(run,t,i,x['field'],x['current'],x['new'],now)); c.execute(f"UPDATE {t} SET {x['field']}=?, data_source=CASE WHEN COALESCE(data_source,'') LIKE '%+fx_h3_fix_20261026%' THEN data_source ELSE COALESCE(data_source,'') || ' +fx_h3_fix_20261026' END WHERE id=?",(x['new'],i)); changed+=1
  if changed: c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES (?,?,?,?,?,?,?,?,?)',(now,'cash_flow_data + canonical_cashflow_data','900340/2026 CFS',changed,'ECOS H3 FX correction approval='+APPROVAL,'fixed ids 177703,454822','H3 corrected values; approval_ref='+APPROVAL,__file__,run))
  c.commit(); out.update(run_id=run if changed else None,changed=changed,backup_rows=changed*2,readback_values=8)
  for x in p:
   for t,i in (('cash_flow_data',x['source_id']),('canonical_cashflow_data',x['canonical_id'])):
    if float(c.execute(f'SELECT {x["field"]} FROM {t} WHERE id=?',(i,)).fetchone()[0])!=float(x['new']): raise RuntimeError('READBACK '+t)
 print(json.dumps(out,ensure_ascii=False,default=str))
if __name__=='__main__': main()
