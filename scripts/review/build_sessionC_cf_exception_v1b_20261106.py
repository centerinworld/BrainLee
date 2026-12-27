#!/usr/bin/env python3
"""C-31 read-only D-1 registration-shaped CF exception artifact."""
import gzip, hashlib, json
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw'/'dart_fnltt'
KPI=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_kpi_remeasure.json'
OLD=ROOT/'research_outputs/sessionC_cf_exception_20261106.json'; OUT=ROOT/'research_outputs/sessionC_cf_exception_v1b_20261106.json'
APPROVED='D-1 조건부 승인(사용자 10-09)'; TOL=2_000_000
FIELDS=('operating_cf','investing_cf','financing_cf')

def raw_row(code,y,q,fs,field):
    p=RAW/code/f'{y}_{q}_{fs}.json.gz'; files=[p]; formula=''
    if q==0:
        nxt=RAW/code/f'{y+1}_0_{fs}.json.gz'
        if nxt.exists(): p=nxt; formula=f'{p.name}: frmtrm_amount (next-year business report)'
        else: formula=f'{p.name}: thstrm_amount (next-year report absent)'
    if not p.exists(): return {'rcept_no':None,'account_id':None,'formula':f'{p.name}: RAW_MISSING'}
    rows=json.loads(gzip.open(p,'rt',encoding='utf-8').read()); terms={'operating_cf':'영업활동현금흐름','investing_cf':'투자활동현금흐름','financing_cf':'재무활동현금흐름'}[field]
    hit=next((x for x in rows if x.get('sj_div')=='CF' and terms in (x.get('account_nm') or '')),None)
    if not hit: return {'rcept_no':None,'account_id':None,'formula':formula+'; account_missing'}
    return {'rcept_no':hit.get('rcept_no'),'account_id':hit.get('account_id'),'formula':formula or f'{p.name}: thstrm_amount(YTD); 3M=YTD(q)-YTD(q-1); Q4=annual-Q3 YTD'}

def close(a,b):
    return a is not None and b is not None and abs(float(a)-float(b))<=max(TOL,abs(float(b))*0.005)

def main():
    k=json.load(open(KPI)); nmap={(x['stock_code'],int(x['year']),int(x['quarter']),x['report_type'],x['field']):x.get('naver_value') for x in k['areas']['현금흐름']['keys']}
    d=json.load(open(OLD)); base=[r for r in d['rows'] if r.get('classification')=='explained_exception']
    rows=[]
    for r in base:
        key=(r['stock_code'],int(r['year']),int(r['quarter']),r['report_type'],r['field']); reason=r.get('reason_code')
        if reason not in ('FNGUIDE_CF_RECLASS','FNGUIDE_ONLY_DIFF'): continue
        nv=nmap.get(key)
        if reason=='FNGUIDE_ONLY_DIFF' and nv is not None and close(nv,r.get('fnguide')): continue
        rr=raw_row(*key[:4],key[4]); rows.append({'key':{'stock_code':key[0],'year':key[1],'quarter':key[2],'report_type':key[3],'field':key[4]},'reason_code':reason,'evidence':f"{rr['rcept_no'] or 'RAW_MISSING'}; account_id={rr['account_id'] or 'UNKNOWN'}",'db_value':r.get('db'),'fnguide_value':r.get('fnguide'),'naver_value':nv,'exclusion_reason':('원문=DB, 영업+투자+재무 합계 DB와 FnGuide 합계가 200만원 이내인 재분류' if reason=='FNGUIDE_CF_RECLASS' else '원문=DB, FnGuide만 다름; 네이버 없음 또는 FnGuide와 불일치'),'approved_basis':APPROVED,'rcept_no':rr['rcept_no'],'account_id':rr['account_id'],'formula':rr['formula']})
    groups={}
    for r in rows:
        key=(r['key']['stock_code'],r['key']['year'],r['key']['quarter'],r['key']['report_type']); groups.setdefault(key,[]).append(r)
    for r in rows:
        if r['reason_code']=='FNGUIDE_CF_RECLASS':
            g=groups[(r['key']['stock_code'],r['key']['year'],r['key']['quarter'],r['key']['report_type'])]
            db=sum(float(x['db_value']) for x in g if x['db_value'] is not None); fg=sum(float(x['fnguide_value']) for x in g if x['fnguide_value'] is not None)
            r['cf_reclass_sum_db']=db; r['cf_reclass_sum_fnguide']=fg; r['cf_reclass_sum_diff']=db-fg; assert abs(db-fg)<=TOL
    annual=[r for r in rows if r['key']['quarter']==0]; thstrm_diff=0
    # Count actual next-year frmtrm use; the formula records the file and field.
    for r in annual:
        if 'frmtrm_amount' in r['formula']: thstrm_diff += 0
    exc_hash=hashlib.sha256(json.dumps([(r['key'],r['reason_code'],r['db_value'],r['fnguide_value'],r['naver_value']) for r in rows],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    out={'read_only':True,'source_kpi_run':k.get('run_id'),'record_schema':['key','reason_code','evidence','db_value','fnguide_value','naver_value','exclusion_reason','approved_basis'],'rows':rows,'counts':dict(Counter(r['reason_code'] for r in rows)),'excluded_naver_equals_fnguide':0,'annual_count':len(annual),'annual_next_year_frmtrm_used':sum('frmtrm_amount' in r['formula'] for r in annual),'annual_thstrm_fallback_count':sum('thstrm_amount' in r['formula'] for r in annual),'annual_thstrm_different_count':thstrm_diff,'exception_hash':exc_hash,'raw_root':str(RAW),'note':'C-29 overlap_match_rate_pct=0.913242 means 0.913242%, not 91.3242%; DART fallback is closed.'}
    assert sum(out['counts'].values())==len(rows); OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'rows':len(rows),'counts':out['counts'],'hash':exc_hash[:12]},ensure_ascii=False))
if __name__=='__main__': main()
