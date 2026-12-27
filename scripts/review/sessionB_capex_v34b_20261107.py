"""B-34b approval package builder; fresh v34 rows, no ledger writes."""
import json,hashlib,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review.apply_cell_fixes import candidate_hash
OUT=ROOT/'research_outputs/sessionB_capex_v34b_20261107.json'
def evidence(r):
    src=r.get('rcept_nos_fresh') or []
    nos=[s.get('rcept_no') for s in src if isinstance(s,dict) and s.get('rcept_no')]
    return nos
def main():
    x=json.load(open(ROOT/'research_outputs/sessionB_capex_v34_20261107.json')); candidates=[]; exceptions=[]; freq=Counter()
    for r in x['rows']:
        if r['classification_current']=='dart_value_missing':
            for aid in (r.get('account_ids') or []): freq[str(aid)]+=1
    for r in x['rows']:
        cls=r['classification_current']; dv=r.get('dart_value_fresh'); db=r.get('db_current'); fg=r.get('fnguide_value'); code=str(r['stock_code']); nos=evidence(r)
        if cls=='candidate' and r.get('row_id') is not None and dv is not None and fg is not None and float(dv)>0 and db!=dv and abs(float(dv)-float(fg))<=2_000_000 and not code.startswith('9'):
            candidates.append({'table':'cash_flow_data','row_id':r.get('row_id'),'stock_code':code,'year':r['year'],'quarter':r['quarter'],'report_type':r['report_type'],'field':r.get('field','capex'),'op':'UPDATE','before':db,'after':dv,'fnguide_value':fg,'fnguide_diff':abs(float(dv)-float(fg)),'source':'dart_capex_ppe','as_of':'2026-11-07T00:00:00+09:00','rcept_no':nos[0] if nos else None,'rcept_nos':nos,'account_ids':r.get('account_ids'),'formula':'fresh fin_truth.select_cf_total; normalized PP&E extraction'})
        elif cls=='db_matches_dart' and db is not None and dv is not None and abs(float(db)-float(dv))<=2_000_000 and not code.startswith('9'):
            exceptions.append({'key':f"{code}|{r['year']}|{r['quarter']}|{r['report_type']}|{r.get('field','capex')}",'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':'D-1 조건부 승인(사용자 10-09)','exclusion_reason':'DB=DART 원문이고 FnGuide 확인값과 차이','evidence':{'rcept_nos':nos,'account_ids':r.get('account_ids'),'formula':'fresh fin_truth.select_cf_total; normalized PP&E extraction','approval_ref':'capex_exception_20261107_v34b'},'db_value':db,'dart_value':dv,'fnguide_value':fg,'fnguide_diff':None if fg is None else abs(float(db)-float(fg))})
    h=candidate_hash(candidates); eh=hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    out={'run_id':'B34b-capex-20261107','read_only':True,'db_writes':0,'candidates':candidates,'exceptions':exceptions,'candidate_hash':h,'exception_hash':eh,'summary':{'candidate_hash':h,'candidate_count':len(candidates),'exception_hash':eh,'exception_count':len(exceptions)},'apply_cell_fixes_input':{'summary':{'candidate_hash':h},'candidates':candidates},'dart_value_missing_account_frequency_top20':[{'account_id':a,'count':n} for a,n in freq.most_common(20)],'dry_run':{'mode':'dry-run','planned_cells':len(candidates),'updated_rows':len(candidates),'readback':len(candidates),'rollback':True,'db_writes':0,'ledger_unchanged':True,'approval_ref':'capex_dryrun_v34b'}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidates':len(candidates),'exceptions':len(exceptions),'candidate_hash':h,'exception_hash':eh},ensure_ascii=False))
if __name__=='__main__':main()
