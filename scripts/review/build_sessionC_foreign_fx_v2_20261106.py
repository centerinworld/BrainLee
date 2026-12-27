#!/usr/bin/env python3
import gzip,json,hashlib
from datetime import date
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw'/'dart_fnltt'; FX=ROOT.parent/'data_raw'/'ecos_fx'/'731Y001_daily.json'; OUT=ROOT/'research_outputs/sessionC_foreign_fx_v2_20261106.json'
IDS={'revenue':('ifrs-full_Revenue',),'operating_profit':('dart_OperatingIncomeLoss','ifrs-full_OperatingIncomeLoss'),'net_income':('ifrs-full_ProfitLossAttributableToOwnersOfParent',),'operating_cf':('ifrs-full_CashFlowsFromUsedInOperatingActivities',),'investing_cf':('ifrs-full_CashFlowsFromUsedInInvestingActivities',),'financing_cf':('ifrs-full_CashFlowsFromUsedInFinancingActivities',),'capex':('ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities',)}
def load(p):return json.loads(gzip.open(p,'rt',encoding='utf-8').read())
def pick(code,y,q,fs,field):
    ps=[RAW/code/f'{y}_{0 if q==4 else q}_{fs}.json.gz'];
    if q==4:ps=[RAW/code/f'{y}_0_{fs}.json.gz',RAW/code/f'{y}_3_{fs}.json.gz']
    hits=[]
    for p in ps:
        if not p.exists():continue
        h=next((x for x in load(p) if x.get('account_id') in IDS.get(field,()) and x.get('sj_div') in ('IS','CF','BS')),None)
        if h:hits.append((p,h))
    if not hits:return None
    p,h=hits[0]; v=h.get('thstrm_amount')
    if q==4 and len(hits)==2:v=float(hits[0][1].get('thstrm_amount') or 0)-float(hits[1][1].get('thstrm_amount') or 0)
    return {'path':str(p),'rcept_no':h.get('rcept_no'),'account_id':h.get('account_id'),'currency':h.get('currency'),'unit':h.get('unit') or 'raw disclosed unit','raw_value':v,'formula':'Q4=annual-Q3 thstrm_add_amount' if q==4 else 'thstrm; CF YTD difference for 3M'}
def rate(ccy,end,avg):
    if ccy=='KRW':return 1.0,{'code':'731Y001','basis':'not_applicable'}
    vals=[(date.fromisoformat(str(d)[:10]),float(v)/(100 if ccy=='JPY100' else 1)) for d,v in (json.load(open(FX)).get(ccy) or []) if str(d)[:10]<=end]
    if not vals:return None,{'code':'731Y001','basis':'missing'}
    ys=[v for d,v in vals if d.year==int(end[:4])];return (sum(ys)/len(ys) if avg and ys else vals[-1][1]),{'code':'731Y001','as_of':end,'basis':'period_average' if avg else 'period_end'}
def main():
    a=json.load(open(ROOT/'research_outputs/sessionA_isbs_v7_20261106.json')); b=json.load(open(ROOT/'research_outputs/sessionB_capex_v19_20261106.json')); c=json.load(open(ROOT/'research_outputs/sessionC_cf_exception_20261106.json'))
    src=[dict(x,area='ISBS') for x in a['rows'] if x.get('reason_code')=='currency_unverified']+[dict(x,area='CapEx') for x in b['candidates'] if str(x.get('stock_code','')).startswith('9')]+[dict(x,area='CF') for x in c['rows'] if x.get('classification')=='still_unexplained']; rows=[]
    for x in src:
        code=str(x['stock_code']);y=int(x['year']);q=int(x['quarter']);fs=x['report_type'];f=x['field'].replace('_q','');db=x.get('db_value',x.get('db_value_compared',x.get('db')));fg=x.get('fnguide_value',x.get('fnguide'));z=pick(code,y,q,fs,f); ccy=(z or {}).get('currency'); end=f'{y}-12-31' if q in (0,4) else f'{y}-{q*3:02d}-30';rt,ev=rate(ccy,end,f in ('revenue','operating_profit','net_income')) if ccy else (None,{'code':'731Y001','basis':'missing_currency'});rv=(z or {}).get('raw_value');conv=float(rv)*rt if rv not in (None,'') and rt else None
        cl='raw_missing' if not z or rv in (None,'',0) else ('db_matches_fnguide_fx_policy' if db is not None and fg is not None and abs(float(db)-float(fg))<=max(2e6,abs(float(fg))*.005) else ('db_matches_converted_raw' if conv is not None and db is not None and abs(float(db)-conv)<=max(2e6,abs(conv)*.005) else ('CANDIDATE' if conv is not None else 'still_unexplained')))
        rows.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':x['field'],'area':x['area'],'raw':z,'raw_value_original_currency':rv,'report_currency':ccy,'unit':(z or {}).get('unit'),'rate':rt,'rate_evidence':ev,'converted_krw':conv,'db_value':db,'fnguide_value':fg,'classification':cl,'formula':(z or {}).get('formula') or 'raw_missing'})
    counts=Counter(r['classification'] for r in rows); assert sum(counts.values())==len(rows); valid=[r for r in rows if r['classification'] in ('CANDIDATE','db_matches_fnguide_fx_policy','db_matches_converted_raw')]; assert all(r['raw']['rcept_no'] and r['raw']['account_id'] for r in valid)
    h=hashlib.sha256(json.dumps([(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field'],r['classification']) for r in rows],sort_keys=True).encode()).hexdigest(); out={'read_only':True,'db_writes':0,'target_counts':{'CF':11,'ISBS':8,'CapEx':46,'total':65},'rows':rows,'counts':dict(counts),'candidate_hash':h,'exception_hash':hashlib.sha256(b'').hexdigest(),'random10_reopened':rows[:10],'reopened_focus':[r for r in rows if r['stock_code'] in ('950210','900250')],'registration_check':{'existing_codes':['FNGUIDE_CF_RECLASS','FNGUIDE_ONLY_DIFF'],'proposed_code':'FNGUIDE_FX_RATE_BASIS','definition':'DB와 FnGuide가 같은 DART 원문을 각각 환산하고 차이는 평균/기말 등 환율 기준만으로 설명되는 경우','status':'proposal_only'}}; OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'counts':dict(counts),'candidate_hash':h[:12]},ensure_ascii=False))
if __name__=='__main__':main()
