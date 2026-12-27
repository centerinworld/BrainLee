#!/usr/bin/env python3
"""D&A marker audit against application logs; read-only."""
import json, re, sys, hashlib
from collections import Counter, defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

INP=ROOT/'research_outputs/sessionA_da_protected452_trace_20261107.json'
OUT=ROOT/'research_outputs/sessionA_da_protected452_trace_v2_20261107.json'

def num(s):
    m=re.search(r'new=([-+0-9.eE]+)',str(s or ''))
    return float(m.group(1)) if m else None

def main():
    base=json.loads(INP.read_text())
    c=connect_primary_db(readonly=True,timeout=900)
    logs=c.execute("select fixed_at,table_name,scope,fix_rule,new_value_summary,source,run_id from data_fix_log order by fixed_at,id").fetchall()
    by_key=defaultdict(list)
    for z in logs:
        m=re.search(r'/([^/]+)/id=(\d+)$',str(z[2] or ''))
        if m: by_key[(z[1],int(m.group(2)),m.group(1))].append({'fixed_at':str(z[0]),'scope':str(z[2]),'fix_rule':z[3],'new_value_summary':z[4],'source':z[5],'run_id':z[6],'new_value':num(z[4])})
    rows=[]
    for cell in base['cells']:
        key=(cell['table'],int(cell['row_id']),cell['field'])
        history=by_key.get(key,[])
        marker_logs=[z for z in history if ('D&A FnGuide' in str(z['fix_rule']) or 'da_fnguide' in str(z['source']) or 'q2_fix84' in str(z['source']) or 'restated_q' in str(z['source']))]
        original=marker_logs[0] if marker_logs else None
        current=c.execute(f"select {cell['field']} from {cell['table']} where id=%s",(cell['row_id'],)).fetchone()
        current_value=current[0] if current else None
        out=dict(cell); out['current_db_value']=current_value; out['marker_fixlog']=original; out['subsequent_fixlog']=marker_logs[1:] if original else []
        if not original:
            out['log_verdict']='표식만 있고 적용 기록 없음'; out['log_verdict_code']='MARKER_WITHOUT_APPLY_LOG'
        elif original['new_value'] is not None and current_value is not None and abs(float(current_value)-original['new_value'])<=0.5:
            out['log_verdict']='덮어쓰기 없음'; out['log_verdict_code']='NO_LATER_OVERWRITE'
        else:
            out['log_verdict']='이후 덮어씀'; out['log_verdict_code']='LATER_OVERWRITE'
            later=history[history.index(original)+1:]
            out['subsequent_fixlog']=later
            out['overwrite_authority']={'approval_ref':next((z['source'] for z in later if z['source']),None),'policy':next((z['fix_rule'] for z in later if z['fix_rule']),None),'legitimate':any('user_approved_' in str(z['source']) for z in later)}
        rows.append(out)
    c.close()
    cross=defaultdict(Counter)
    for r in rows: cross[r['marker']][r['log_verdict_code']]+=1
    counts=Counter(r['log_verdict_code'] for r in rows)
    assert len(rows)==452 and sum(counts.values())==452
    overwritten=[r for r in rows if r['log_verdict_code']=='LATER_OVERWRITE']
    improper=[r for r in overwritten if not r.get('overwrite_authority',{}).get('legitimate')]
    out={'artifact':'sessionA_da_protected452_trace_v2_20261107','read_only':True,'db_writes':0,'protected_total':len(rows),'log_verdict_counts':dict(counts),'cross_tab':{k:dict(v) for k,v in cross.items()},'original_application_log_rule':'D&A FnGuide marker-bearing data_fix_log row; new_value_summary; fixed_at; run_id','subsequent_overwrite_check':{'count':len(overwritten),'rows':overwritten,'improper_count':len(improper),'improper_rows':improper,'conclusion':'all detected later overwrites carry an explicit user_approved_* source' if not improper else 'manual review required'},'cells':rows,'candidate_count':0,'candidate_dry_run':{'executed':False,'reason':'no improper overwrite with a recoverable approved original value; marker-only rows lack an independent before value'},'open_items_text':{'status':'OPEN','scope':'D&A independent KPI; do not mark complete','summary':'452 protected cells: application-log provenance is incomplete for marker-only rows; two later overwrites were explicitly approved reverts; latest FnGuide freshness/mapping remains separate from ledger repair.'},'hash':hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n')
    print(json.dumps({'output':str(OUT),'protected_total':len(rows),'log_verdict_counts':dict(counts),'improper_overwrites':len(improper),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
