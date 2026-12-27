#!/usr/bin/env python3
"""Read-only retention check for recent repair runs."""
import argparse, json, random, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

BASE_RUNS=['ofs_insert_20261029_d78259964','ofs_insert_20261029_7da7a12449','da_direct_20261029_f0dab4ad15','da_q4fx_revert_20261029_6fdf0cc041','da_direct_q_20261029_27362b4586','krx_share_sync_20261029_b6c6f82981']
ID_RE=re.compile(r'\bid=(\d+)')
NUM_RE=re.compile(r'^new=(None|[-+]?\d+(?:\.\d+)?)$')
APPROVED_TAGS=('fnguide_direct_da_','+r1_','+ofs_fill')

def parse_value(s):
    m=NUM_RE.match(str(s or ''))
    if not m or m.group(1)=='None': return None
    return float(m.group(1))

def row_target(r):
    m=ID_RE.search(str(r[1] or ''))
    return int(m.group(1)) if m else None

def changed_classification(source):
    source=str(source or '')
    return 'SUPERSEDED_BY_APPROVED' if any(tag in source for tag in APPROVED_TAGS) else 'OVERWRITTEN'

def discover_runs(c):
    extra=[x[0] for x in c.execute("select distinct run_id from data_fix_log where run_id like %s or run_id like %s order by run_id",('%price_official_fill%','%price_official_volume%')).fetchall()]
    return BASE_RUNS+extra

def check_run(c, run, seed):
    if run.startswith('krx_share_sync_'):
        manifest=ROOT/'research_outputs'/'krx_share_history_sync_inserted_20261030.json'
        if manifest.exists():
            payload=json.loads(manifest.read_text(encoding='utf-8')); rows=payload.get('rows',[])
            random.Random(seed).shuffle(rows); rows=rows[:50]; details=[]
            for x in rows:
                cur=c.execute('select shares_issued,source from security_share_history where stock_code=%s and effective_from=%s',(x['stock_code'],x['effective_from'])).fetchone()
                ok=bool(cur) and abs(float(cur[0])-float(x['shares_issued']))<=0.5 and cur[1]=='KRX'
                details.append({'table':'security_share_history','scope':x['stock_code']+'/'+x['effective_from'],'expected':x['shares_issued'],'current':cur[0] if cur else None,'current_data_source':cur[1] if cur else None,'status':'retained' if ok else 'changed'})
            return {'run_id':run,'logged_rows':payload.get('db_writes',0),'sampled_cells':len(details),'retained':sum(d['status']=='retained' for d in details),'changed':sum(d['status']!='retained' for d in details),'superseded_by_approved':0,'overwritten':sum(d['status']!='retained' for d in details),'changed_cells':[d for d in details if d['status']!='retained'],'unavailable_log_rows':0,'unavailable_examples':[]}
    logs=c.execute('select table_name,scope,new_value_summary,source from data_fix_log where run_id=%s order by id',(run,)).fetchall()
    samples=[]; unavailable=[]
    for r in logs:
        expected=parse_value(r[2]); rid=row_target(r)
        if rid is None:
            unavailable.append({'table':r[0],'scope':r[1],'reason':'NO_ROW_LEVEL_ID'})
            continue
        samples.append({'table':r[0],'scope':r[1],'id':rid,'expected':expected,'source':r[3]})
    random.Random(seed).shuffle(samples); samples=samples[:50]
    kept=changed=[]
    details=[]
    for x in samples:
        try:
            cur=c.execute('select * from '+x['table']+' where id=%s',(x['id'],)).fetchone()
            if not cur: details.append({**x,'status':'MISSING_ROW'}); continue
            cols=[z[0] for z in c.execute("select column_name from information_schema.columns where table_name=%s order by ordinal_position",(x['table'],)).fetchall()]
            parts=str(x.get('scope','')).split('/')
            requested=parts[-2] if len(parts)>=2 else None
            field=requested if requested in cols else next((f for f in ('depreciation_q','depreciation','depreciation_amortization','close','volume','shares_issued') if f in cols),None)
            current=cur[cols.index(field)] if field else None
            source=cur[cols.index('data_source')] if 'data_source' in cols else None
            ok=(current is None and x['expected'] is None) or (current is not None and x['expected'] is not None and abs(float(current)-float(x['expected']))<=0.5)
            details.append({**x,'field':field,'current':current,'current_data_source':source,'status':'retained' if ok else 'changed'})
        except Exception as e: details.append({**x,'status':'ERROR','error':str(e)})
    kept=sum(d['status']=='retained' for d in details); changed=sum(d['status']!='retained' for d in details)
    changed_cells=[d for d in details if d['status']!='retained']
    for d in changed_cells: d['classification']=changed_classification(d.get('current_data_source'))
    return {'run_id':run,'logged_rows':len(logs),'sampled_cells':len(samples),'retained':kept,'changed':changed,'superseded_by_approved':sum(d.get('classification')=='SUPERSEDED_BY_APPROVED' for d in changed_cells),'overwritten':sum(d.get('classification')=='OVERWRITTEN' for d in changed_cells),'changed_cells':changed_cells,'unavailable_log_rows':len(unavailable),'unavailable_examples':unavailable[:10]}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--output',default='research_outputs/fix_retention_baseline_20261030.json'); ap.add_argument('--seed',type=int,default=20261030); a=ap.parse_args()
    c=connect_primary_db(readonly=True,timeout=900); results=[check_run(c,r,a.seed) for r in discover_runs(c)]
    out={'read_only':True,'db_writes':0,'sample_size':50,'seed':a.seed,'results':results,'totals':{'retained':sum(x['retained'] for x in results),'changed':sum(x['changed'] for x in results),'superseded_by_approved':sum(x['superseded_by_approved'] for x in results),'overwritten':sum(x['overwritten'] for x in results)}}
    Path(a.output).write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str),encoding='utf-8'); print(json.dumps({'output':a.output,'runs':len(results),'db_writes':0,'retained':sum(x['retained'] for x in results),'changed':sum(x['changed'] for x in results)},ensure_ascii=False))
if __name__=='__main__': main()
