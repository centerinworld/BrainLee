"""B-34 full residual rescan using fresh operating fin_truth reads; read-only."""
import json,sys,hashlib
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
OUT=ROOT/'research_outputs/sessionB_capex_v34_20261107.json'
def main():
    base=json.load(open(ROOT/'research_outputs/sessionB_capex_v28b_20261107.json'))['all_cells']
    excluded=set()
    for f in ('sessionB_capex_v23_20261106.json','sessionB_capex_v25b_20261106.json','sessionB_capex_v28b_20261107.json','sessionB_capex_v33_20261107.json'):
        p=ROOT/'research_outputs'/f
        if p.exists():
            x=json.load(open(p))
            for k in ('candidates','exceptions'):
                for r in x.get(k,[]):
                    if r.get('stock_code') is None or r.get('year') is None or r.get('quarter') is None or r.get('report_type') is None: continue
                    excluded.add((str(r.get('stock_code')),int(r.get('year')),int(r.get('quarter')),str(r.get('report_type')),str(r.get('field','capex'))))
    c=connect_primary_db(readonly=True,timeout=900); ledger={ (str(r[0]),int(r[1]),int(r[2]),str(r[3])):(r[4],r[5],r[6]) for r in c.execute('select stock_code,year,quarter,report_type,id,capex,capex_q from cash_flow_data') if r[1] is not None and r[2] is not None and r[3] is not None }; c.close()
    rows=[]; cross=Counter()
    for old in base:
        key=(str(old['stock_code']),int(old['year']),int(old['quarter']),str(old['report_type']),str(old.get('field','capex')))
        if key in excluded: continue
        d=v21.dart(key[0],key[1],key[2],key[3]); dv=d.get('value'); fg=old.get('fnguide_value'); led=ledger.get(key[:4]); db=None if not led else (led[2] if key[4]=='capex_q' else led[1]); reason=[]
        if key[0].startswith('9'): cls='foreign'; reason.append('foreign')
        elif key[0] in {'001720','042520','050860','093380'}: cls='non_december'; reason.append('non_december')
        elif dv is None: cls='dart_value_missing'; reason.append('raw_or_account_missing')
        elif float(dv)<=0: cls='non_positive'; reason.append('non_positive')
        elif db is not None and abs(float(db)-float(dv))<=2_000_000: cls='db_matches_dart'
        elif fg is not None and abs(float(dv)-float(fg))<=2_000_000 and db!=dv: cls='candidate'
        else: cls='hold_source_disagree'
        cross[(old.get('classification'),cls)]+=1
        rows.append({**old,'db_current':db,'dart_value_fresh':dv,'fnguide_value':fg,'classification_current':cls,'reason_codes':reason,'rcept_nos_fresh':d.get('sources',[])})
    counts=Counter(r['classification_current'] for r in rows)
    out={'run_id':'B34-capex-20261107','read_only':True,'db_writes':0,'input_cells_after_exclusion':len(rows),'exclusions':len(base)-len(rows),'classification_counts':dict(counts),'previous_to_current':{f'{a}->{b}':n for (a,b),n in cross.items()},'rows':rows,'candidate_hash':hashlib.sha256(json.dumps([r for r in rows if r['classification_current']=='candidate'],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'exception_hash':hashlib.sha256(json.dumps([r for r in rows if r['classification_current']=='db_matches_dart'],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True,'note':'candidate/exception rows require final evidence packaging; no apply performed'},'missing_subreasons':dict(Counter(r['reason_codes'][0] for r in rows if r['classification_current']=='dart_value_missing'))}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'input':len(rows),'counts':dict(counts),'cross':out['previous_to_current']},ensure_ascii=False))
if __name__=='__main__':main()
