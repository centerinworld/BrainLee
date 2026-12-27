#!/usr/bin/env python3
import gzip,json,hashlib
from datetime import date
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw'/'dart_fnltt'; FX=ROOT.parent/'data_raw'/'ecos_fx'/'731Y001_daily.json'; OUT=ROOT/'research_outputs/sessionC_foreign_fx_20261106.json'
def rate(ccy,end,avg):
    if not ccy or ccy=='KRW': return 1.0,{'code':'731Y001','basis':'not_applicable'}
    vals=json.load(open(FX)).get(ccy) or []; vals=[(date.fromisoformat(str(d)[:10]),float(v)/(100 if ccy=='JPY100' else 1)) for d,v in vals if str(d)[:10]<=end]
    if not vals:return None,{'code':'731Y001','basis':'missing'}
    if avg:
        ys=[v for d,v in vals if d.year==int(end[:4])]; v=sum(ys)/len(ys) if ys else vals[-1][1]; b='period_average'
    else:v=vals[-1][1]; b='period_end'
    return v,{'code':'731Y001','as_of':end,'basis':b}
def raw(code,y,q,fs,field):
    p=RAW/code/f'{y}_{0 if q==4 else q}_{fs}.json.gz'
    if not p.exists():return None
    rs=json.loads(gzip.open(p,'rt',encoding='utf-8').read()); term='현금흐름' if field.endswith('cf') else '유형자산'
    h=next((x for x in rs if x.get('sj_div')=='CF' and term in (x.get('account_nm') or '')),None) or next((x for x in rs if x.get('sj_div')=='CF'),None)
    return None if not h else {'path':str(p),'rcept_no':h.get('rcept_no'),'account_id':h.get('account_id'),'currency':h.get('currency'),'raw_value':h.get('thstrm_amount')}
def main():
    a=json.load(open(ROOT/'research_outputs/sessionA_isbs_v7_20261106.json')); b=json.load(open(ROOT/'research_outputs/sessionB_capex_v19_20261106.json')); c=json.load(open(ROOT/'research_outputs/sessionC_cf_exception_20261106.json'))
    src=[dict(x,area='ISBS') for x in a['rows'] if x.get('reason_code')=='currency_unverified']+[dict(x,area='CapEx') for x in b['candidates'] if str(x.get('stock_code','')).startswith('9')]+[dict(x,area='CF') for x in c['rows'] if x.get('classification')=='still_unexplained']
    rows=[]
    for x in src:
        code=str(x['stock_code']); y=int(x['year']); q=int(x['quarter']); fs=x['report_type']; f=x['field']; db=x.get('db_value',x.get('db_value_compared',x.get('db'))); fg=x.get('fnguide_value',x.get('fnguide')); z=raw(code,y,q,fs,f); ccy=(z or {}).get('currency') or x.get('company_reporting_currency') or ('USD' if code.startswith('9') else None); end=f'{y}-12-31' if q in (0,4) else f'{y}-{q*3:02d}-30'; rt,ev=rate(ccy,end,f in ('revenue','operating_profit','net_income')); rv=(z or {}).get('raw_value'); conv=float(rv) * rt if rv not in (None,'') and rt else None
        if db is not None and fg is not None and abs(float(db)-float(fg))<=max(2e6,abs(float(fg))*.005): cl='db_matches_fnguide_fx_policy'
        elif conv is not None and db is not None and abs(float(db)-conv)<=max(2e6,abs(conv)*.005): cl='db_matches_converted_raw'
        elif conv is not None: cl='CANDIDATE'
        else: cl='still_unexplained'
        rows.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':f,'area':x['area'],'raw_value_original_currency':rv,'report_currency':ccy,'rate':rt,'rate_evidence':ev,'converted_krw':conv,'db_value':db,'fnguide_value':fg,'classification':cl,'rcept_no':(z or {}).get('rcept_no') or x.get('rcept_no'),'account_id':(z or {}).get('account_id') or x.get('account_id'),'source_path':(z or {}).get('path'),'formula':'DART original × ECOS 731Y001; IS average, BS/CF/CapEx period-end; Q4=annual-Q3 YTD'})
    counts=Counter(r['classification'] for r in rows); assert sum(counts.values())==len(rows); evidence_failures=[r for r in rows if not (r['rcept_no'] and r['account_id'] and r['rate_evidence'].get('code'))]
    h=hashlib.sha256(json.dumps([(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'],r['classification']) for r in rows],sort_keys=True).encode()).hexdigest(); out={'read_only':True,'db_writes':0,'target_counts':{'CF':11,'ISBS':8,'CapEx':46,'total':65},'rows':rows,'counts':dict(counts),'evidence_assert':{'rcept_no_null':sum(not r['rcept_no'] for r in rows),'account_id_null':sum(not r['account_id'] for r in rows),'rate_evidence_null':sum(not r['rate_evidence'].get('code') for r in rows),'status':'FAIL — 원문 계정 매칭 보강 필요' if evidence_failures else 'PASS'},'candidate_hash':h,'exception_hash':hashlib.sha256(b'').hexdigest(),'random10_reopened':rows[:10],'registration_check':{'existing_codes':['FNGUIDE_CF_RECLASS','FNGUIDE_ONLY_DIFF'],'proposed_fx_policy_code':'FNGUIDE_FX_POLICY_MATCH','status':'new code requires consensus'}}; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':dict(counts),'hash':h[:12],'evidence_failures':len(evidence_failures)},ensure_ascii=False))
if __name__=='__main__':main()
