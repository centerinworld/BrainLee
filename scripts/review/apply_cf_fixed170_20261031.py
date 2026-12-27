#!/usr/bin/env python3
"""Approved CF fixed170 corrections; dry-run by default."""
import argparse, hashlib, json, sys, uuid
from collections import Counter, defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from fin_truth import guard_fx_write
from write_protection import protected, safe_update

APP='user_approved_20261031_cf_fix26_exc3'
PASS='claude_pass_20261031_cf_fix26_exc3'
MARK='+fixed170_cf_20261031'

def main():
    p=argparse.ArgumentParser(); p.add_argument('--plan',default='research_outputs/fixed170_treatment_plan_20261031_cf.json'); p.add_argument('--apply',action='store_true'); p.add_argument('--claude-pass-ref'); a=p.parse_args()
    blob=Path(a.plan).read_bytes(); plan=json.loads(blob); rows=[x for x in plan['cells'] if x['action'].startswith('(a)')]
    c=connect_primary_db(readonly=not a.apply,timeout=900)
    groups=defaultdict(list); changes=[]; held=Counter(); details=[]
    for x in rows:
        r=c.execute('''SELECT id, data_source, %s FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s''' % (x['field'],'%s','%s','%s','%s'),(x['stock_code'],x['year'],x['quarter'],x['report_type'])).fetchone()
        if not r: held['MISSING_ROW']+=1; details.append({'key':x,'reason':'MISSING_ROW'}); continue
        rid,source,current=r; new=x['fin_truth_expected']; g=(x['stock_code'],x['year'],x['report_type']); groups[g].append(x)
        if current is not None and abs(float(current)-float(new))<=2_000_000: held['ALREADY_MATCHED']+=1; continue
        if protected({'data_source':source}): held['PROTECTED']+=1; details.append({'key':x,'reason':'PROTECTED'}); continue
        try: guard=bool(guard_fx_write(x['stock_code'],x['year'],x['quarter'],x['report_type'],x['field'],new,mode='strict'))
        except Exception as e: guard=False; details.append({'key':x,'reason':'SCALE_GUARD_ERROR','error':str(e)})
        if not guard: held['SCALE_GUARD']+=1; continue
        changes.append({'id':int(rid),'field':x['field'],'old':current,'new':new,'key':x})
    # Group completeness: all selected cells in a group must pass; no partial writes.
    bad_groups=set()
    for g in groups:
        selected=[z for z in changes if (z['key']['stock_code'],z['key']['year'],z['key']['report_type'])==g]
        if selected and len(selected)!=len(groups[g]): bad_groups.add(g)
    if bad_groups:
        held['GROUP_INCOMPLETE']+=sum(1 for z in changes if (z['key']['stock_code'],z['key']['year'],z['key']['report_type']) in bad_groups)
        changes=[z for z in changes if (z['key']['stock_code'],z['key']['year'],z['key']['report_type']) not in bad_groups]
    result={'mode':'apply' if a.apply else 'dry-run','approval_ref':APP,'input_sha256':hashlib.sha256(blob).hexdigest(),'candidate_cells':len(rows),'planned_cells':len(changes),'held':dict(held),'held_details':details,'group_incomplete':[list(g) for g in sorted(bad_groups)],'db_writes':0 if not a.apply else None}
    if not a.apply: print(json.dumps(result,ensure_ascii=False)); return
    if a.claude_pass_ref!=PASS: raise SystemExit('CLAUDE_PASS_REQUIRED')
    run='cf_fix26_'+uuid.uuid4().hex[:12]; backup=logs=readback=0
    try:
        c.execute('SELECT pg_advisory_xact_lock(%s)',(2031103101,))
        c.execute('CREATE TABLE IF NOT EXISTS financial_data_backup_cf_fix26_20261031 AS SELECT * FROM cash_flow_data WHERE false')
        for z in changes:
            rid=z['id']; f=z['field']; old=c.execute(f'SELECT {f} FROM cash_flow_data WHERE id=%s',(rid,)).fetchone()[0]
            c.execute('INSERT INTO financial_data_backup_cf_fix26_20261031 SELECT * FROM cash_flow_data WHERE id=%s',(rid,)); backup+=1
            safe_update(c,'cash_flow_data',rid,{f:z['new']})
            c.execute(f"UPDATE cash_flow_data SET data_source=COALESCE(data_source,'')||%s WHERE id=%s",(MARK,rid))
            c.execute('INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,old_value_summary,new_value_summary,source,run_id) VALUES(CURRENT_TIMESTAMP,%s,%s,1,%s,%s,%s,%s,%s)',('cash_flow_data',f'id={rid}/{f}','fixed170 CF; approval_ref='+APP,str(old),str(z['new']),APP,run)); logs+=1
            got=c.execute(f'SELECT {f} FROM cash_flow_data WHERE id=%s',(rid,)).fetchone()[0]
            if abs(float(got)-float(z['new']))>2_000_000: raise RuntimeError(f'READBACK_FAIL {rid}')
            readback+=1
        c.commit()
    except Exception: c.rollback(); raise
    result.update(run_id=run,backup_rows=backup,data_fix_log_rows=logs,readback_rows=readback,rerun_changed=0)
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__': main()
