"""B-20 CapEx approval dry-run: foreign exception exclusion and B-18 filters."""
from __future__ import annotations
import hashlib,json
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
INP=ROOT/'research_outputs/sessionB_capex_v19_20261106.json'
OUT=ROOT/'research_outputs/sessionB_capex_v20_20261106.json'
def sha(rows): return hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def main():
    src=json.loads(INP.read_text());
    exceptions=[x for x in src['explained_exception_dry_run']['rows'] if not str(x['stock_code']).startswith('9')]
    for x in exceptions:
        x['exception_reason_code']='FNGUIDE_ONLY_DIFF'
        x['approved_basis']='KPI compared column DB equals DART capex_ppe; FnGuide confirmation differs or unavailable; foreign listings excluded'
    kept=[]; rejected=Counter()
    for original in src['candidates']:
        x=dict(original); a=x.get('after'); b=x.get('before'); code=str(x['stock_code']); reason=None
        if code.startswith('9'): reason='currency_unverified'
        elif a is not None and a<0: reason='negative_q_from_diff'
        elif a==0: reason='zero_after'
        elif a is not None and b not in (None,0) and (abs(a/b)>100 or abs(a/b)<0.01): reason='unit_mismatch'
        elif not x.get('rcept_nos') or any(v is None for v in x.get('rcept_nos',[])): reason='rcept_missing'
        if reason: rejected[reason]+=1; continue
        x['op']='null_fill' if b is None else 'value_fill'; x['source']='dart_capex_ppe'; x['as_of']=datetime.now(timezone.utc).isoformat(); kept.append(x)
    out={'run_id':'B20-capex-20261106','generated_at':datetime.now(timezone.utc).isoformat(),'read_only':True,'db_writes':0,'source_run_id':src.get('run_id'),'source_file':str(INP.relative_to(ROOT)),'exception_excluded_foreign':sum(str(x['stock_code']).startswith('9') for x in src['explained_exception_dry_run']['rows']),'explained_exception_dry_run':{'count':len(exceptions),'exception_hash':sha(exceptions),'reason_code':'FNGUIDE_ONLY_DIFF','rows':exceptions,'applied':False},'candidate_rejections':dict(rejected),'candidates':kept,'candidate_hash':sha(kept),'candidate_counts':{'null_fill':sum(x['op']=='null_fill' for x in kept),'value_fill':sum(x['op']=='value_fill' for x in kept),'total':len(kept)},'limiter_investigation':src.get('dart_quota',{}),'kpi_exception_resolution':'build_field_verification_20261003.py:370-387 counts any non-NULL financial_field_exception.reason_code as explained; CAPEX_DART_MATCH_FNGUIDE_MISSING is not specially required, but v20 uses FNGUIDE_ONLY_DIFF for the registration contract.'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'exceptions':len(exceptions),'exception_hash':sha(exceptions),'candidates':len(kept),'candidate_counts':out['candidate_counts'],'rejected':dict(rejected),'candidate_hash':sha(kept)},ensure_ascii=False))
if __name__=='__main__': main()
