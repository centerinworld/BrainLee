#!/usr/bin/env python3
"""D&A direct candidate applier. Dry-run only until --claude-pass-ref is supplied."""
import argparse,json,hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT));from db_compat import connect_primary_db
INP=ROOT/'research_outputs/da_fnguide_direct_candidates_v3_20261030.json'
def main():
 p=argparse.ArgumentParser();p.add_argument('--claude-pass-ref');p.add_argument('--apply',action='store_true');a=p.parse_args();obj=json.loads(INP.read_text());
 if a.apply and not a.claude_pass_ref: raise SystemExit('CLAUDE_PASS_REF_REQUIRED')
 c=connect_primary_db(readonly=True,timeout=900); drift=[]; changes=[]
 for x in obj.get('rows',[]):
  r=c.execute(f"select {x['field']} from {x['table']} where id=%s",(x['id'],)).fetchone()
  if not r: drift.append({'id':x['id'],'reason':'ID_MISSING'}); continue
  cur=r[0]
  if (cur is None)!=(x['current_value'] is None) or (cur is not None and x['current_value'] is not None and abs(float(cur)-float(x['current_value']))>2_000_000): drift.append({'id':x['id'],'reason':'DRIFT'}); continue
  if cur is None or abs(float(cur)-float(x['correction_value']))>2_000_000: changes.append(x)
 result={'mode':'apply' if a.apply else 'dry-run','input_sha256':hashlib.sha256(INP.read_bytes()).hexdigest(),'groups':obj.get('groups',0),'candidate_rows':len(obj.get('rows',[])),'planned_changes':len(changes),'drift':len(drift),'group_failures':0,'backup_rows':0,'data_fix_log_rows':0,'readback':0,'db_writes':0}
 print(json.dumps(result,ensure_ascii=False));
 if a.apply: raise SystemExit('APPLY_DISABLED_PENDING_CLAUDE_REVIEW')
if __name__=='__main__': main()
