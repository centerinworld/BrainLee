#!/usr/bin/env python3
"""Relabel verified CapEx cells from FnGuide-direct to DART CapEx PPE."""
import argparse, datetime, hashlib, json, re, sys, uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from write_protection import protected

INP=ROOT/'research_outputs/capex_dart_relabel512_20261031.json'
APP='user_approved_20261031_capex_dart_relabel512'
OLD='+fnguide_direct_capex_q_20261031'
NEW='+dart_capex_ppe'

def main():
 p=argparse.ArgumentParser(); p.add_argument('--apply',action='store_true'); a=p.parse_args()
 blob=INP.read_bytes(); sha=hashlib.sha256(blob).hexdigest(); rows=json.loads(blob)['rows']
 c=connect_primary_db(readonly=not a.apply,timeout=900)
 plan=[]; held=[]
 for x in rows:
  r=c.execute('SELECT id,data_source FROM cash_flow_data WHERE id=%s',(int(x['id']),)).fetchone()
  if not r: held.append({'id':x['id'],'reason':'ID_MISSING'}); continue
  if OLD not in str(r[1] or ''): held.append({'id':x['id'],'reason':'OLD_MARKER_MISSING'}); continue
  if protected({'data_source':r[1]}): plan.append({'id':int(r[0]),'old':r[1]})
  else: held.append({'id':x['id'],'reason':'WRITE_PROTECTION_REJECT'})
 print(json.dumps({'mode':'apply' if a.apply else 'dry-run','input_sha256':sha,'input_cells':len(rows),'planned_cells':len(plan),'held':len(held),'held_reasons':{k:sum(1 for h in held if h['reason']==k) for k in sorted({h['reason'] for h in held})},'db_writes':0},ensure_ascii=False))
 if not a.apply:return
 run='capex_dart_relabel_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10]
 try:
  c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103131,))
  c.execute('CREATE TABLE IF NOT EXISTS cash_flow_data_backup_capex_dart_relabel_20261031 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM cash_flow_data WHERE false')
  logs=0
  for x in plan:
   rid=x['id']; old=x['old']
   c.execute('INSERT INTO cash_flow_data_backup_capex_dart_relabel_20261031 SELECT t.*, %s FROM cash_flow_data t WHERE t.id=%s',(run,rid))
   c.execute("UPDATE cash_flow_data SET data_source=REPLACE(data_source,%s,%s),updated_at=CURRENT_TIMESTAMP WHERE id=%s AND data_source LIKE %s",(OLD,NEW,rid,'%'+OLD+'%'))
   c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('cash_flow_data',f'capex_relabel/id={rid}','source relabel only','old='+str(old),'old_marker='+OLD+'; new_marker='+NEW,APP,run)); logs+=1
  for x in plan:
   r=c.execute('SELECT data_source FROM cash_flow_data WHERE id=%s',(x['id'],)).fetchone()
   if NEW not in str(r[0] or '') or OLD in str(r[0] or ''): raise SystemExit(f'READBACK_FAIL {x["id"]}')
  c.commit()
 except BaseException:
  c.rollback(); raise
 print(json.dumps({'run_id':run,'changed':len(plan),'data_fix_log_rows':logs,'backup_rows':len(plan),'readback_ok':len(plan),'input_sha256':sha},ensure_ascii=False))
if __name__=='__main__': main()
