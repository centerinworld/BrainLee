#!/usr/bin/env python3
"""Apply the approved protected-row-excluded D&A subset atomically."""
import hashlib,json,subprocess,sys,uuid
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from write_protection import protected

PLAN=ROOT/'research_outputs/sessionC_da_apply_plan_v8s_20261106.json'
OUT=ROOT/'research_outputs/sessionC_da_applied_v8s_20261106.json'
APP='agent_consensus_20261106_da_fnguide_20261106_v8s'
HASH_PREFIX='2ae1dc40d96f03bf'

def ch(rows):
    return hashlib.sha256('\n'.join(sorted(f"{x['row_id']}|{x['field']}|{x['before']}|{x['after']}" for x in rows)).encode()).hexdigest()

def main():
    p=json.loads(PLAN.read_text(encoding='utf-8')); rows=p['subset_candidates']; actual=ch(rows)
    if len(rows)!=328 or not actual.startswith(HASH_PREFIX): raise SystemExit(f'SUBSET_ASSERT_FAIL {len(rows)} {actual}')
    c=connect_primary_db(readonly=False,timeout=900)
    active=c.execute("select count(*) from pg_stat_activity where pid<>pg_backend_pid() and state<>'idle' and (query ilike '%update%cash_flow_data%' or query ilike '%update%financial_data%' or query ilike '%insert%cash_flow_data%' or query ilike '%insert%financial_data%')").fetchone()[0]
    if active: raise SystemExit(f'OTHER_WRITER_ACTIVE {active}')
    plans=[]; held=[]
    for x in rows:
        r=c.execute(f"select {x['field']},data_source,stock_code,year,quarter,report_type from {x['table']} where id=%s",(x['row_id'],)).fetchone()
        if not r: held.append({'row_id':x['row_id'],'reason':'ROW_MISSING'}); continue
        cur,source,code,y,q,fs=r; equal=(cur is None and x['before'] is None) or (cur is not None and x['before'] is not None and abs(float(cur)-float(x['before']))<=1e-6)
        if not equal: held.append({'row_id':x['row_id'],'field':x['field'],'current':cur,'before':x['before'],'reason':'DRIFT'}); continue
        if protected({'data_source':source}): held.append({'row_id':x['row_id'],'field':x['field'],'data_source':source,'reason':'PROTECTED'}); continue
        plans.append((x,source))
    if held: raise SystemExit(json.dumps({'reason':'PREFLIGHT_FAILED','held':held},ensure_ascii=False))
    backups={'cash_flow_data':'cash_flow_data_backup_20261106_da_fnguide_v8s','financial_data':'financial_data_backup_20261106_da_fnguide_v8s'}
    run='da_fnguide_v8s_'+uuid.uuid4().hex[:12]; backup_counts=Counter(); log_rows=0
    try:
        c.execute('select pg_advisory_xact_lock(%s)',(2031106207,))
        for table,bak in backups.items(): c.execute(f'create table if not exists {bak} as select * from {table} where false')
        for x,source in plans:
            c.execute(f'insert into {backups[x["table"]]} select * from {x["table"]} where id=%s',(x['row_id'],)); backup_counts[x['table']]+=1
        if backup_counts['cash_flow_data']!=100 or backup_counts['financial_data']!=228: raise RuntimeError(f'BACKUP_COUNT_ASSERT {dict(backup_counts)}')
        for x,source in plans:
            t=x['table']; f=x['field']; rid=x['row_id']; before=x['before']; after=x['after']
            c.execute(f"update {t} set {f}=%s,data_source=coalesce(data_source,'')||%s where id=%s and {f} is not distinct from %s",(after,' +fnguide_direct_da_v8s',rid,before))
            check=c.execute(f"select {f} from {t} where id=%s",(rid,)).fetchone()
            if not check or check[0] is None or abs(float(check[0])-float(after))>1e-6: raise RuntimeError(f'CONCURRENT_DRIFT {t} {rid} {f}')
            scope=json.dumps({'row_id':rid,'column':f,'before':before,'after':after,'as_of':x['as_of'],'backup_table':backups[t]},ensure_ascii=False)
            c.execute('insert into data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) values(current_timestamp,%s,%s,1,%s,%s,%s,%s,%s)',(t,scope,'D&A FnGuide direct v8s; approval_ref='+APP,str(before),str(after),'fnguide_direct; approval_ref='+APP+'; as_of='+str(x['as_of'])+'; backup_table='+backups[t],run)); log_rows+=1
        c.commit()
    except Exception: c.rollback(); raise
    mismatches=[]
    for x,source in plans:
        got=c.execute(f"select {x['field']} from {x['table']} where id=%s",(x['row_id'],)).fetchone()[0]
        if abs(float(got)-float(x['after']))>1e-6: mismatches.append({'row_id':x['row_id'],'field':x['field'],'got':got,'after':x['after']})
    kpi_after=None
    cmd=[str(ROOT/'venv/bin/python'),str(ROOT/'scripts/review/build_field_verification_20261003.py'),'--dry-run','--run-id','field_verif_20261106_da_apply_v8s_dryrun']
    proc=subprocess.run(cmd,cwd=str(ROOT),capture_output=True,text=True,timeout=900)
    dry=ROOT/'research_outputs/field_verif_20261106_da_apply_v8s_dryrun_baseline_dryrun.json'
    if dry.exists():
        d=json.loads(dry.read_text()); kpi_after=d.get('summary',{}).get('감가상각');
    result={'run_id':run,'approval_ref':APP,'candidate_hash':actual,'active_writers':active,'backup_tables':backups,'backup_rows':dict(backup_counts),'applied_rows':len(plans),'readback_rows':len(plans)-len(mismatches),'readback_mismatches':mismatches,'data_fix_log_rows':log_rows,'kpi_before':p['kpi_before'],'kpi_after':kpi_after,'kpi_dryrun_run_id':'field_verif_20261106_da_apply_v8s_dryrun','kpi_dryrun_rc':proc.returncode,'db_writes':len(plans)}
    OUT.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)); print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__': main()
