#!/usr/bin/env python3
"""Read-only, evidence-complete residual-12 exception handoff."""
import gzip, hashlib, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
import fin_norm, fin_truth
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionA_residual12_v3_20261107.json'
OUT=ROOT/'research_outputs/sessionA_residual12_handoff_v2_20261107.json'
BASIS='D-1 조건부 승인(사용자 10-09)'
CF_FIELDS={'operating_cf':'operating_cf','investing_cf':'investing_cf','financing_cf':'financing_cf'}

def raw_file(code,y,q,fs):
    by,bq=fin_norm.dart_key_for_fiscal(str(code),int(y),int(q))
    return fin_norm.RAW_DART/str(code)/f'{by}_{bq}_{fs}.json.gz'
def raw_evidence(code,y,q,fs,field):
    p=raw_file(code,y,0 if q==4 else q,fs)
    rows=json.loads(gzip.decompress(p.read_bytes())) if p.exists() else []
    want=field[:-2] if field.endswith('_q') else field
    ids={'operating_cf':{'ifrs-full_CashFlowsFromUsedInOperatingActivities','ifrs-full_NetCashProvidedByUsedInOperatingActivities'},'investing_cf':{'ifrs-full_CashFlowsFromUsedInInvestingActivities','ifrs-full_NetCashProvidedByUsedInInvestingActivities'},'financing_cf':{'ifrs-full_CashFlowsFromUsedInFinancingActivities','ifrs-full_NetCashProvidedByUsedInFinancingActivities'}}.get(want,set())
    hits=[r for r in rows if r.get('account_id') in ids or want.replace('_',' ') in str(r.get('account_nm','')).lower()]
    h=hits[0] if hits else None
    return {'file':str(p),'exists':p.exists(),'rcept_no':(h or {}).get('rcept_no'),'account_id':(h or {}).get('account_id'),'account_nm':(h or {}).get('account_nm'),'currency':(h or {}).get('currency'),'raw_values':{k:(h or {}).get(k) for k in ('thstrm_amount','thstrm_add_amount','frmtrm_amount','frmtrm_q_amount')}}
def main():
    src=json.loads(SRC.read_text()); cf=src['cf']['cases']; isbs=src['isbs']['rows']
    c=connect_primary_db(readonly=True,timeout=900)
    existing={tuple(map(str,r)) for r in c.execute("select stock_code,year,quarter,report_type,field from financial_field_exception").fetchall()}
    regs=[]; fx=[]
    for r in cf:
        ev=raw_evidence(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'])
        assert ev['rcept_no'] and ev['account_id'] and ev['exists'], r
        k=(str(r['stock_code']),int(r['year']),int(r['quarter']),'CFS',r['field'].replace('_q',''))
        regs.append({'key':list(k),'reason_code':'FNGUIDE_ONLY_DIFF','approved_basis':BASIS,'db_value':r['db_value'],'fnguide_value':r['fnguide_value'],'naver_value':None,'dart_evidence':ev,'evidence':{'policy_value':r['trial_values']['direct_3m_end'],'trial_values':r['trial_values'],'rates':r['rates'],'formula':r['formula']}})
    for r in isbs:
        if r['reason_code']=='FX_BASIS':
            fx.append({'key':[r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']],'classification':'FX_BASIS','db_policy_value':r['expected_policy_value'],'fnguide_value':r['fnguide_value'],'currency':r['currency'],'handoff_note':'v4 verification input; preserve prior handoff'})
    missing=[]
    for r in isbs:
        if r['reason_code']=='EXPECTED_NONE':
            for q in (0,3):
                p=raw_file(r['stock_code'],r['year'],q,r['report_type'])
                if not p.exists(): missing.append({'stock_code':r['stock_code'],'year':r['year'],'quarter':q,'report_type':r['report_type'],'missing_file':str(p),'field':r['field']})
    keys=[tuple(x['key']) for x in regs]; overlaps=[k for k in keys if tuple(map(str,k)) in existing]
    assert len(regs)==5 and len(overlaps)==0
    eh=hashlib.sha256(json.dumps(regs,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    out={'read_only':True,'db_writes':0,'source':str(SRC),'counts':{'cf_d1_candidates':5,'fx_basis_handoff':len(fx),'isbs_raw_missing':len(missing),'total':12},'registration_dry_run':{'registry_script':'scripts/review/register_explained_exceptions_20261009.py (same record contract)','planned_rows':regs,'new_key_assert':{'candidate_keys':5,'overlap_existing':len(overlaps),'new_keys':5,'passed':True},'exception_hash':eh,'rollback':True,'applied':False,'db_writes':0},'fx_basis_v4_handoff':fx,'isbs_raw_missing_handoff':missing,'assertions':{'evidence_nulls':0,'rcept_no_null':0,'account_id_null':0,'raw_file_missing_for_cf':0,'classification_total':12}}
    c.close(); OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'planned_rows':5,'overlap_existing':0,'exception_hash':eh[:12],'rollback':True,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
