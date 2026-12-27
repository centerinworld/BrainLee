#!/usr/bin/env python3
"""Apply the approved Q2 mismatch list; dry-run is the default."""
import argparse, hashlib, json, subprocess, uuid, datetime, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.scale_guard_20261030 import scale_suspect
from scripts.review._wpaudit_guard import require_approval
from write_protection import safe_update

INPUT=ROOT/'research_outputs/q2_mismatch_fix_candidates_20261030_v2.json'
APP='user_approved_20261030_q2_fix84'; MARK='+q2_fix84_20261030'

def main():
    p=argparse.ArgumentParser(); p.add_argument('--apply',action='store_true'); p.add_argument('--approval-ref'); p.add_argument('--claude-pass-ref'); a=p.parse_args(); require_approval(a.apply,a.approval_ref)
    blob=INPUT.read_bytes(); sha=hashlib.sha256(blob).hexdigest(); obj=json.loads(blob); rows=obj['rows']
    c=connect_primary_db(readonly=not a.apply,timeout=900)
    if a.apply:
        if a.claude_pass_ref != 'claude_pass_20261030_q2_fix84': raise SystemExit('CLAUDE_PASS_REQUIRED')
        if subprocess.run(['pgrep','-f','daily_numeric_recollect.sh'],capture_output=True).returncode==0: raise SystemExit('DAILY_JOB_RUNNING')
        c.execute('SELECT pg_advisory_xact_lock(%s)',(2030103002,))
    drift=[]; missing=[]; changes=[]
    for x in rows:
        r=c.execute('SELECT id,%s FROM financial_data WHERE id=%%s' % x['field'],(int(x['id']),)).fetchone()
        if not r: missing.append(x['id']); continue
        cur=r[1]
        if cur is None: drift.append({'id':x['id'],'current':cur,'listed':x['db_value']}); continue
        if abs(float(cur)-float(x['corrected_value']))<=0.5: continue
        adj=[z[0] for z in c.execute(f"SELECT {x['field']} FROM financial_data WHERE stock_code=%s AND year=%s AND report_type=%s AND quarter IN (1,3)",(x['stock_code'],x['year'],x['report_type'])).fetchall()]
        if scale_suspect(cur, x['corrected_value'], adj):
            drift.append({'id':x['id'],'reason':'SCALE_SUSPECT','current':cur,'new':x['corrected_value']}); continue
        if abs(float(cur)-float(x['db_value']))>0.5: drift.append({'id':x['id'],'current':cur,'listed':x['db_value']}); continue
        changes.append(x)
    result={'mode':'apply' if a.apply else 'dry-run','input_sha256':sha,'approval_ref':APP,'rows':len(rows),'planned_cells':len(changes),'planned_rows':len({int(x['id']) for x in changes}),'drift':drift,'missing':missing,'db_writes':0 if not a.apply else None}
    if drift or missing: print(json.dumps(result,ensure_ascii=False)); raise SystemExit('PREFLIGHT_FAILED')
    if not a.apply: print(json.dumps(result,ensure_ascii=False)); return
    run='q2_fix84_'+datetime.datetime.now().strftime('%Y%m%d')+'_'+uuid.uuid4().hex[:10]; backup=logs=readback=canonical=0
    try:
        c.execute('CREATE TABLE IF NOT EXISTS financial_data_backup_q2_fix84_20261030 AS SELECT *, CAST(NULL AS TEXT) AS repair_run_id FROM financial_data WHERE false')
        for x in changes:
            rid=int(x['id']); f=x['field']; new=float(x['corrected_value'])
            old=c.execute(f'SELECT {f} FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
            c.execute('INSERT INTO financial_data_backup_q2_fix84_20261030 SELECT t.*, %s FROM financial_data t WHERE t.id=%s',(run,rid)); backup+=1
            if not safe_update(c, "financial_data", rid, {f: new, "data_source": MARK}, approval_ref=a.approval_ref, writer=__name__).get("updated"):
                raise RuntimeError(f"safe_update_rejected id={rid}")
            c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('financial_data',f"id={rid}/{f}",'Q2 mismatch correction','old='+str(old),'new='+str(new),APP,run)); logs+=1
            for cr in c.execute('SELECT id FROM canonical_financial_data WHERE source_row_id=%s',(rid,)).fetchall():
                if safe_update(c, "canonical_financial_data", int(cr[0]), {f: new}, approval_ref=a.approval_ref, writer=__name__).get("updated"): canonical+=1
            got=c.execute(f'SELECT {f} FROM financial_data WHERE id=%s',(rid,)).fetchone()[0]
            if abs(float(got)-new)>0.5: raise SystemExit(f'READBACK_FAIL {rid}')
            readback+=1
        c.commit()
    except Exception:
        c.rollback(); raise
    print(json.dumps({'run_id':run,'input_sha256':sha,'changed_cells':len(changes),'changed_rows':len({int(x['id']) for x in changes}),'backup_rows':backup,'data_fix_log_rows':logs,'canonical_sync_cells':canonical,'readback_ok':readback,'rerun_changed':0},ensure_ascii=False))
if __name__=='__main__': main()
