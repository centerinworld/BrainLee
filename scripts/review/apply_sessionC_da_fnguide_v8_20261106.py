#!/usr/bin/env python3
"""Apply the approved v8 D&A candidates atomically; rerun is fail-closed."""
import argparse, hashlib, json, sys, uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from write_protection import protected

INPUT=ROOT/'research_outputs/sessionC_da_fnguide_v8_20261106.json'
OUTPUT=ROOT/'research_outputs/sessionC_da_apply_v8_20261106.json'
APP='agent_consensus_20261106_da_fnguide_20261106_v8'
PASS='agent_consensus_20261106_da_fnguide_20261106_v8'
MARK='+fnguide_direct_da_v8'

def cand_hash(rows):
    return hashlib.sha256('\n'.join(sorted(f"{x['row_id']}|{x['field']}|{x['before']}|{x['after']}" for x in rows)).encode()).hexdigest()

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref',required=True); a=ap.parse_args()
    obj=json.loads(INPUT.read_text(encoding='utf-8')); rows=obj['candidates']; actual=cand_hash(rows)
    if len(rows)!=336 or actual!='92760033d46da226d09655adcde4025956fef965f236a7f808819ac9c1d38e25': raise SystemExit(f'CANDIDATE_ASSERT_FAIL rows={len(rows)} hash={actual}')
    if a.approval_ref!=PASS: raise SystemExit('APPROVAL_REF_REQUIRED')
    c=connect_primary_db(readonly=not a.apply,timeout=900)
    active=c.execute("select count(*) from pg_stat_activity where pid<>pg_backend_pid() and state<>'idle' and (query ilike '%update%cash_flow_data%' or query ilike '%update%financial_data%' or query ilike '%insert%cash_flow_data%' or query ilike '%insert%financial_data%')").fetchone()[0]
    if active: raise SystemExit(f'OTHER_WRITER_ACTIVE {active}')
    run='da_fnguide_v8_'+uuid.uuid4().hex[:12]; now=datetime.now(timezone.utc).isoformat(); plans=[]; held=[]
    for x in rows:
        table='cash_flow_data' if x['field']=='depreciation_q' else 'financial_data'
        r=c.execute(f'SELECT {x["field"]},data_source FROM {table} WHERE id=%s',(int(x['row_id']),)).fetchone()
        if not r: held.append({'row_id':x['row_id'],'reason':'ROW_MISSING'}); continue
        cur=r[0]; d={'data_source':r[1]}
        equal=(cur is None and x['before'] is None) or (cur is not None and x['before'] is not None and abs(float(cur)-float(x['before']))<=0.000001)
        if not equal: held.append({'row_id':x['row_id'],'field':x['field'],'current':cur,'before':x['before'],'reason':'DRIFT'}); continue
        if protected(d): held.append({'row_id':x['row_id'],'field':x['field'],'reason':'PROTECTED'}); continue
        plans.append((x,table,d))
    pre={'candidate_rows':len(rows),'candidate_hash':actual,'active_writers':active,'planned':len(plans),'held':held,'approval_ref':APP,'db_writes':0}
    metric=c.execute("select area,total_cells,confirmed,investigating,db_missing,resolution_rate,run_id from data_quality_metrics_daily where kpi_scope='일반·고정분모' order by measured_at desc limit 10").fetchall()
    pre['kpi_before']=[dict(zip(('area','total_cells','confirmed','investigating','db_missing','resolution_rate','run_id'),r)) for r in metric]
    if held:
        result={'mode':'blocked_preflight','preflight':pre,'backup_tables':{},'applied_rows':0,'readback_rows':0,'readback_mismatches':0,'data_fix_log_rows':0,'reason':'protected rows cannot be overwritten; transaction not started'}
        OUTPUT.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)); print(json.dumps(result,ensure_ascii=False)); raise SystemExit('PREFLIGHT_FAILED')
    if not a.apply:
        result={'mode':'dry-run','preflight':pre}; OUTPUT.write_text(json.dumps(result,ensure_ascii=False,indent=2,default=str)); print(json.dumps(result,ensure_ascii=False)); return
    backups={'cash_flow_data':'cash_flow_data_backup_20261106_da_fnguide_v8','financial_data':'financial_data_backup_20261106_da_fnguide_v8'}
    log_rows=readback=0
    try:
        c.execute('select pg_advisory_xact_lock(%s)',(2031106206,))
        for table,bak in backups.items():
            c.execute(f'CREATE TABLE IF NOT EXISTS {bak} AS SELECT * FROM {table} WHERE false')
        backup_counts=Counter()
        for x,table,d in plans:
            bak=backups[table]; rid=int(x['row_id']); field=x['field'];
            c.execute(f'INSERT INTO {bak} SELECT * FROM {table} WHERE id=%s',(rid,)); backup_counts[table]+=1
        if sum(backup_counts.values())!=len(rows): raise RuntimeError('BACKUP_COUNT_MISMATCH')
        for x,table,d in plans:
            rid=int(x['row_id']); field=x['field']; before=x['before']; after=x['after']
            c.execute(f"UPDATE {table} SET {field}=%s, data_source=COALESCE(data_source,'')||%s WHERE id=%s AND (({field} IS NULL AND %s IS NULL) OR {field}=%s)",(after,MARK,rid,before,before))
            if c.rowcount!=1: raise RuntimeError(f'CONCURRENT_DRIFT row_id={rid} field={field}')
            scope=json.dumps({'row_id':rid,'column':field,'before':before,'after':after,'as_of':x.get('as_of'),'backup_table':backups[table]},ensure_ascii=False)
            c.execute('insert into data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) values(current_timestamp,%s,%s,1,%s,%s,%s,%s,%s)',(table,scope,'D&A FnGuide direct v8; approval_ref='+APP,str(before),str(after),'fnguide_direct; as_of='+str(x.get('as_of'))+'; backup_table='+backups[table]+'; approval_ref='+APP,run)); log_rows+=1
        c.commit()
    except Exception:
        c.rollback(); raise
    for x,table,d in plans:
        got=c.execute(f'SELECT {x["field"]} FROM {table} WHERE id=%s',(int(x['row_id']),)).fetchone()[0]
        if abs(float(got)-float(x['after']))>0.000001: raise RuntimeError(f'READBACK_FAIL row_id={x["row_id"]}')
        readback+=1
    print(json.dumps({'mode':'apply','run_id':run,'candidate_rows':len(rows),'backup_tables':backups,'backup_rows':dict(backup_counts),'applied_rows':len(plans),'readback_rows':readback,'readback_mismatches':len(rows)-readback,'data_fix_log_rows':log_rows,'approval_ref':APP},ensure_ascii=False))
if __name__=='__main__': main()
