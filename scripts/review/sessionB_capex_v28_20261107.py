"""B-28 read-only CapEx residual classification using fin_truth's normalized DART extractor."""
import hashlib,json,sys
from collections import Counter
from datetime import date,datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review import sessionB_capex_v21_20261106 as v21
KEY=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
OUT=ROOT/'research_outputs/sessionB_capex_v28_20261107.json'
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*.005)
def sign(v): return 'positive' if v is not None and float(v)>0 else 'negative' if v is not None and float(v)<0 else 'zero'
def main():
    keys=json.load(open(KEY))['areas']['CapEx']['keys']
    applied=set()
    for p in ('sessionB_capex_v23_20261106.json','sessionB_capex_v25b_20261106.json'):
        try:
            d=json.load(open(ROOT/'research_outputs'/p)); applied |= {(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']),str(x.get('field','capex'))) for x in d.get('candidates',d.get('A_candidates',[]))}
        except FileNotFoundError: pass
    c=connect_primary_db(readonly=True,timeout=900)
    fg_map={(str(r[0]),int(r[1]),int(r[2]),str(r[3])):r[4] for r in c.execute("select stock_code,year,quarter,report_type,fnguide_value from financial_field_verification where field='capex'").fetchall()}
    exc={(str(r[0]),int(r[1]),int(r[2]),str(r[3]),str(r[4])) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception where field in ('capex','capex_q')").fetchall()}
    rows=[]; counts=Counter(); candidates=[]; exceptions=[]; old_exclusion=Counter()
    for q in keys:
        code,y,quarter,fs=str(q['stock_code']),int(q['year']),int(q['quarter']),str(q['report_type']); key=(code,y,quarter,fs,'capex')
        if key in exc or key in applied: counts['excluded_already_resolved']+=1; continue
        d=v21.dart(code,y,quarter,fs); src=d.get('sources',[]); dv=d.get('value'); paths=[s.get('path') for s in src if s.get('path')];
        row=c.execute("select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id limit 1",(code,y,quarter,fs)).fetchone()
        field='capex' if quarter==0 else 'capex_q'; db=(row[1] if field=='capex' else row[2]) if row else None
        rcepts=[s.get('rcept_no') for s in src]; accounts=[s.get('account_id') for s in src]
        fg=fg_map.get((code,y,quarter,fs))
        if code.startswith('9'): cls='excluded_foreign_listing'
        elif not src or all(s.get('reason')=='RAW_FILE_MISSING' for s in src): cls='raw_missing'
        elif dv is None: cls='dart_value_missing'
        elif not rcepts or any(x in (None,'') for x in rcepts) or not accounts or any(x in (None,'','UNKNOWN') for x in accounts): cls='dart_value_missing_evidence'
        elif close(db,dv): cls='db_matches_dart'
        else: cls='candidate' if fg is not None and close(dv,fg) else 'hold_source_disagree'
        if row is None and cls in ('candidate','db_matches_dart'): cls='dart_value_missing_no_ledger_row'
        if quarter==4 and cls not in ('excluded_foreign_listing','raw_missing','dart_value_missing','dart_value_missing_evidence','dart_value_missing_no_ledger_row'): 
            # Keep D-6 as the comparison basis; do not substitute Q4 annual values.
            formula='annual - Q3 YTD (D-6)'
        elif quarter==0: formula='annual policy basis (2023-24 frmtrm, otherwise thstrm)'
        else: formula='Q1 thstrm direct; Q2-Q3 YTD difference after sign normalization'
        rec={**q,'stock_code':code,'year':y,'quarter':quarter,'report_type':fs,'row_id':int(row[0]) if row else None,'table':'cash_flow_data','field':field,'db_value':db,'dart_value':dv,'fnguide_value':fg,'classification':cls,'rcept_nos':rcepts,'account_ids':accounts,'formula':formula,'source':'dart_capex_ppe','raw_paths':paths,'period_start':v21.fiscal_period(code,y,quarter)[0],'period_end':v21.fiscal_period(code,y,quarter)[1],'as_of':datetime.now(timezone.utc).isoformat()}
        rows.append(rec);counts[cls]+=1
        if cls=='candidate':
            candidates.append({'table':'cash_flow_data','row_id':rec['row_id'],'stock_code':code,'year':y,'quarter':quarter,'report_type':fs,'field':field,'op':'UPDATE','before':db,'after':dv,'source':'dart_capex_ppe','as_of':rec['as_of'],'rcept_no':rcepts[0],'rcept_nos':rcepts,'account_ids':accounts,'formula':formula})
        if cls=='db_matches_dart':
            rec.update({'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':'D-1 조건부 승인(사용자 10-09)','exclusion_reason':'정규화 DART 원문과 원장 일치; FnGuide 차이','evidence':{'rcept_nos':rcepts,'account_ids':accounts,'formula':formula,'approval_ref':'capex_exception_20261107_v28'}});exceptions.append(rec)
    c.close(); assert sum(v for k,v in counts.items() if k!='excluded_already_resolved')==len(rows)
    candidate_hash=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    exception_hash=hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    payload={'run_id':'B28-capex-20261107','read_only':True,'db_writes':0,'input_kpi_count':len(keys),'excluded_existing_or_applied':counts.get('excluded_already_resolved',0),'classification_counts':dict(counts),'candidates':candidates,'exceptions':exceptions,'all_cells':rows,'candidate_hash':candidate_hash,'exception_hash':exception_hash,'summary':{'candidate_hash':candidate_hash,'candidate_count':len(candidates),'exception_hash':exception_hash,'exception_count':len(exceptions)},'apply_cell_fixes_input':{'summary':{'candidate_hash':candidate_hash},'candidates':candidates},'notes':['CapEx raw outflows normalized with abs before any difference.','The prior 127 residual mismatches remain improvement work and are not proposed for correction here.']}
    OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'kpi':len(keys),'counts':dict(counts),'candidate':len(candidates),'exceptions':len(exceptions),'candidate_hash':candidate_hash,'exception_hash':exception_hash},ensure_ascii=False))
if __name__=='__main__':main()
