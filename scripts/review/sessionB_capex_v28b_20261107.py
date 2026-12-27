"""B-28b strict CapEx residual classification; read-only and new output only."""
import hashlib,json,sys
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
OUT=ROOT/'research_outputs/sessionB_capex_v28b_20261107.json'
BLACK=set()
for code in ('068790',):
    for fs in ('CFS','OFS'): BLACK.add((code,2023,None,fs))
for y in (2024,2025): BLACK.add(('005500',y,None,'OFS'))
for y in (2023,2024,2025,2026): BLACK.add(('104480',y,None,'OFS'))
for code,y,fs in (('002210',2023,'OFS'),('051630',2023,'OFS'),('010960',2025,'OFS')): BLACK.add((code,y,None,fs))
def close2(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def main():
    keys=json.load(open(KEY))['areas']['CapEx']['keys']; applied=set()
    for p in ('sessionB_capex_v23_20261106.json','sessionB_capex_v25b_20261106.json'):
        try:
            d=json.load(open(ROOT/'research_outputs'/p)); applied|={(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x.get('field','capex'))) for x in d.get('candidates',d.get('A_candidates',[]))}
        except FileNotFoundError: pass
    c=connect_primary_db(readonly=True,timeout=900)
    fg={(str(r[0]),int(r[1]),int(r[2]),str(r[3])):r[4] for r in c.execute("select stock_code,year,quarter,report_type,fnguide_value from financial_field_verification where field='capex'").fetchall()}
    exc={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field in ('capex','capex_q')").fetchall()}
    rows=[]; candidates=[]; exceptions=[]; counts=Counter()
    for q in keys:
        code,y,quarter,fs=str(q['stock_code']),int(q['year']),int(q['quarter']),str(q['report_type']); key=(code,y,quarter,fs,'capex'); bkey=(code,y,None,fs)
        if key in exc or key in applied: counts['excluded_already_resolved']+=1; continue
        d=v21.dart(code,y,quarter,fs); src=d.get('sources',[]); dv=d.get('value'); fgv=fg.get((code,y,quarter,fs));
        row=c.execute("select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id limit 1",(code,y,quarter,fs)).fetchone(); field='capex' if quarter==0 else 'capex_q'; db=(row[1] if field=='capex' else row[2]) if row else None
        rcepts=[s.get('rcept_no') for s in src]; accounts=[s.get('account_id') for s in src]; base={'stock_code':code,'year':y,'quarter':quarter,'report_type':fs,'field':field,'row_id':int(row[0]) if row else None,'db_value':db,'dart_value':dv,'fnguide_value':fgv,'rcept_nos':rcepts,'account_ids':accounts,'raw_paths':[s.get('path') for s in src],'formula':'annual policy / Q4 D-6 / normalized YTD difference','source':'dart_capex_ppe','as_of':datetime.now(timezone.utc).isoformat()}
        if bkey in BLACK: cls='excluded_blacklist'; base['exclusion_reason']='prior Claude/sessionD rejection or hold'
        elif code.startswith('9'): cls='excluded_foreign_listing'
        elif not src or all(s.get('reason')=='RAW_FILE_MISSING' for s in src): cls='dart_raw_missing'
        elif dv is None: cls='dart_value_missing'
        elif not rcepts or any(v in (None,'') for v in rcepts) or not accounts or any(v in (None,'UNKNOWN') for v in accounts): cls='dart_value_missing_evidence'
        elif row is None: cls='dart_value_missing_no_ledger_row'
        elif dv<=0: cls='excluded_nonpositive_after'
        elif close2(db,dv): cls='db_matches_dart'
        elif fgv is not None and close2(dv,fgv): cls='candidate'
        else: cls='hold_source_disagree'
        base['classification']=cls; rows.append(base);counts[cls]+=1
        if cls=='candidate':
            assert fgv is not None and abs(float(dv)-float(fgv))<=2_000_000 and float(dv)>0
            candidates.append({'table':'cash_flow_data','row_id':base['row_id'],'stock_code':code,'year':y,'quarter':quarter,'report_type':fs,'field':field,'op':'UPDATE','before':db,'after':dv,'source':'dart_capex_ppe','as_of':base['as_of'],'rcept_no':rcepts[0],'rcept_nos':rcepts,'account_ids':accounts,'fnguide_value':fgv,'formula':base['formula']})
        elif cls=='db_matches_dart':
            assert abs(float(db)-float(dv))<=2_000_000
            base.update({'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':'D-1 조건부 승인(사용자 10-09)','exclusion_reason':'DB=DART normalized raw; FnGuide differs','evidence':{'rcept_nos':rcepts,'account_ids':accounts,'formula':base['formula'],'approval_ref':'capex_exception_20261107_v28b'}}); exceptions.append(base)
    c.close(); assert sum(v for k,v in counts.items() if k!='excluded_already_resolved')==len(rows)
    ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); eh=hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'B28b-capex-20261107','read_only':True,'db_writes':0,'kpi_count':len(keys),'classification_counts':dict(counts),'candidates':candidates,'exceptions':exceptions,'all_cells':rows,'candidate_hash':ch,'exception_hash':eh,'summary':{'candidate_hash':ch,'candidate_count':len(candidates),'exception_hash':eh,'exception_count':len(exceptions)},'blacklist':[list(x) for x in sorted(BLACK)],'assertions':{'candidate_fnguide_abs_2m':True,'candidate_after_positive':True,'exception_db_dart_abs_2m':True,'candidate_evidence_null':sum(not x.get('rcept_no') or not x.get('account_ids') for x in candidates)==0}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'counts':dict(counts),'candidate':len(candidates),'exceptions':len(exceptions),'candidate_hash':ch,'exception_hash':eh},ensure_ascii=False))
if __name__=='__main__':main()
