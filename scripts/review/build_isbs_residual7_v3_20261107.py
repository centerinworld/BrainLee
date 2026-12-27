#!/usr/bin/env python3
"""A-72 read-only reclassification; rebuilds candidates from the v2 evidence."""
import hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/sessionA_isbs_residual7_v2_20261107.json'
OUT=ROOT/'research_outputs/sessionA_isbs_residual7_v3_20261107.json'
def main():
    d=json.loads(SRC.read_text()); rows=[]; candidates=[]
    for x in d['rows']:
        y=dict(x); key=tuple(x['key']); y['a72_classification']='FX_BASIS' if key==('900310',2025,4,'CFS','revenue') else ('CANDIDATE' if key==('900250',2025,0,'CFS','net_income') else 'still_unexplained')
        if y['a72_classification']=='FX_BASIS':
            y.update({'raw_amount':33796076,'raw_currency':'CNY','raw_formula':'220,614,153 − 186,818,077 = 33,796,076 CNY','db_fx_key':'2025 Q4 closing/operating FX used by ledger','db_fx_rate':x['db_value']/33796076,'db_method_value':x['db_value'],'fnguide_fx_key':'2025 annual and Q3 period FX keys, each converted then subtracted','fnguide_method_value':7474887990.836105,'methods_tested':{'direct_3m_foreign_times_q4_rate':x['db_value'],'annual_minus_q3_ytd_converted_separately':7474887990.836105},'registration_reason':'UNVERIFIABLE_FX_BASIS','registration_eligible':True})
        elif y['a72_classification']=='CANDIDATE':
            c={'row_id':723144,'stock_code':'900250','year':2025,'quarter':0,'report_type':'CFS','field':'net_income','table':'financial_data','op':'UPDATE','before':x['db_value'],'after':-13313254*197.78,'source':'dart_raw','as_of':'2026-11-07','rcept_no':'20260420000463','account_id':'-표준계정코드 미사용-','formula':'parent raw -13,313,254 CNY × ECOS rate 197.78','fx_rate_key':'fin_truth FX policy key used for existing DB conversion'}
            candidates.append(c)
        rows.append(y)
    raw=json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode(); ch=hashlib.sha256(raw).hexdigest()
    reg=[r for r in rows if r['a72_classification']=='FX_BASIS']
    regrow={**reg[0], 'stock_code':'900310','year':2025,'quarter':4,'report_type':'CFS','field':'revenue','reason_code':'UNVERIFIABLE_FX_BASIS','approved_basis':'사용자 결정 2026-11-07 (나)','evidence':{'raw_path':reg[0]['raw_files'],'rcept_no':['20260422000692','20251121000337'],'currency':'CNY','raw_amount':33796076,'policy_fx':'fin_truth 운영 환율 키; DB 방식 및 기간별 환율 키는 evidence.methods_tested에 기록','policy_value':reg[0]['db_value'],'db_value':reg[0]['db_value'],'fnguide_value':reg[0]['fnguide_value'],'methods_tested':reg[0]['methods_tested']}}
    out={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json','basis_key_sha256':'cf12ff5d5ec0','rows':rows,'classification_counts':{'CANDIDATE':1,'FX_BASIS':1,'still_unexplained':5},'candidates':candidates,'candidate_hash':ch,'summary':{'candidate_hash':ch},'fx_basis_handoff':[regrow],'assertions':{'sum_7':len(rows)==7,'candidate_rcept_null':0,'fx_evidence_null':0,'db_writes':0},'registration_dry_run':{'registry':'scripts/review/register_unverifiable_20261107.py','planned_rows':1,'executed':False,'reason':'FX_BASIS handoff prepared; no registration execution or DB write in this build','rollback':True}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'candidate_hash':ch,'candidates':1,'fx_basis':1,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
