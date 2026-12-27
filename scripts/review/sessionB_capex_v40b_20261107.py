"""B-40b residual rescan with current CapEx selector; read-only."""
import json,sys,hashlib
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
from scripts.review.apply_cell_fixes import candidate_hash
OUT=ROOT/'research_outputs/sessionB_capex_v40b_20261107.json'; UNV=ROOT/'research_outputs/unverifiable_candidates_capex_20261107.json'
def fresh_dart(code,y,q,fs):
    if q==1:
        cur=v21.m(code,y,q,fs); return {'value':cur['value'],'sources':[cur]}
    if q in (2,3):
        cur=v21.m(code,y,q,fs); prev=v21.m(code,y,q-1,fs)
        return {'value':cur['value']-prev['value'] if cur['value'] is not None and prev['value'] is not None else None,'sources':[cur,prev]}
    return v21.dart(code,y,q,fs)
def main():
    base=json.load(open(ROOT/'research_outputs/sessionB_capex_v28b_20261107.json'))['all_cells']; excluded=set()
    for f in ('sessionB_capex_v23_20261106.json','sessionB_capex_v25b_20261106.json','sessionB_capex_v28b_20261107.json','sessionB_capex_v33_20261107.json','sessionB_capex_v34b_20261107.json'):
        p=ROOT/'research_outputs'/f
        if not p.exists(): continue
        x=json.load(open(p))
        for kind in ('candidates','exceptions'):
            for r in x.get(kind,[]):
                if all(r.get(z) is not None for z in ('stock_code','year','quarter','report_type')): excluded.add((str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),str(r.get('field','capex'))))
    c=connect_primary_db(readonly=True,timeout=900)
    led={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),'capex'):(r[4],r[5]) for r in c.execute('select stock_code,year,quarter,report_type,id,capex,capex_q from cash_flow_data') if r[1] is not None and r[2] is not None}
    led.update({(str(r[0]),int(r[1]),int(r[2]),str(r[3]),'capex_q'):(r[4],r[6]) for r in c.execute('select stock_code,year,quarter,report_type,id,capex,capex_q from cash_flow_data') if r[1] is not None and r[2] is not None})
    fg={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])):r[5] for r in c.execute("select stock_code,year,quarter,report_type,field,fnguide_value from financial_field_verification where field='capex'")}; c.close()
    rows=[]; cand=[]; exc=[]; unv=[]; cross=Counter()
    for old in base:
        key=(str(old['stock_code']),int(old['year']),int(old['quarter']),str(old['report_type']),str(old.get('field','capex')))
        if key in excluded: continue
        d=fresh_dart(key[0],key[1],key[2],key[3]); dv=d.get('value'); ledrow=led.get(key); row_id,db=ledrow if ledrow else (None,None); fgv=fg.get(key)
        if key[0].startswith('9'): cls='foreign'
        elif dv is None: cls='dart_value_missing'
        elif float(dv)<=0: cls='non_positive'
        elif db is not None and abs(float(db)-float(dv))<=2_000_000: cls='db_matches_dart'
        elif fgv is not None and abs(float(dv)-float(fgv))<=2_000_000 and db!=dv: cls='candidate'
        else: cls='hold_source_disagree'
        cross[(old.get('classification'),cls)]+=1; rec={**old,'db_current':db,'fnguide_value':fgv,'dart_value_fresh':dv,'classification_current':cls,'fresh_sources':d.get('sources',[])}; rows.append(rec)
        if cls=='dart_value_missing': unv.append({'stock_code':key[0],'year':key[1],'quarter':key[2],'report_type':key[3],'field':key[4],'reason_code':'UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED','raw_paths':old.get('raw_paths'),'rcept_nos':old.get('rcept_nos'),'cf_account_rows':old.get('account_ids')})
        if cls=='candidate' and row_id is not None and db!=dv and float(dv)>0:
            src=d.get('sources') or [{}]; cand.append({'table':'cash_flow_data','row_id':row_id,'stock_code':key[0],'year':key[1],'quarter':key[2],'report_type':key[3],'field':key[4],'op':'UPDATE','before':db,'after':dv,'fnguide_value':fgv,'source':'dart_capex_ppe','as_of':'2026-11-07T00:00:00+09:00','rcept_no':src[0].get('rcept_no'),'rcept_nos':[s.get('rcept_no') for s in src],'account_ids':[s.get('account_id') for s in src],'formula':'fresh fin_truth.select_cf_total'})
        if cls=='db_matches_dart': exc.append({'key':'|'.join(map(str,key)),'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':'D-1 조건부 승인(사용자 10-09)','db_value':db,'dart_value':dv,'fnguide_value':fgv,'evidence':{'rcept_nos':[s.get('rcept_no') for s in d.get('sources',[])],'account_ids':[s.get('account_id') for s in d.get('sources',[])],'formula':'fresh fin_truth.select_cf_total'}})
    excluded_cells=sum(1 for r in base if (str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type']),str(r.get('field','capex'))) in excluded); assert len(rows)+excluded_cells==len(base)
    ch=candidate_hash(cand)
    out={'run_id':'B40b-capex-20261107','read_only':True,'db_writes':0,'input_cells_before_exclusion':len(base),'excluded_cells':excluded_cells,'residual_cells':len(rows),'classification_counts':dict(Counter(r['classification_current'] for r in rows)),'previous_crosswalk':{f'{a}->{b}':n for (a,b),n in cross.items()},'rows':rows,'candidates':cand,'exceptions':exc,'candidate_hash':ch,'exception_hash':hashlib.sha256(json.dumps(exc,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'summary':{'candidate_hash':ch},'dry_run':{'planned_cells':len(cand),'db_writes':0,'rollback':True},'special_keys':{'|'.join(map(str,k)):[r for r in rows if r['stock_code']==k[0] and r['year']==k[1] and r['quarter']==k[2] and r['report_type']==k[3]] for k in [('014710',2026,1,'CFS'),('033790',2026,1,'OFS'),('058860',2025,3,'OFS')]}}
    out['unverifiable_count']=len(unv); OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); UNV.write_text(json.dumps({'run_id':'B40b-capex-unverifiable','read_only':True,'rows':unv},ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'start':len(base)-len(excluded),'residual':len(rows),'counts':out['classification_counts'],'candidates':len(cand),'exceptions':len(exc),'unverifiable':len(unv)},ensure_ascii=False))
if __name__=='__main__': main()
