"""IS/BS v6: compare ledger values with period-aligned DART raw evidence."""
import gzip,json,sys,hashlib,random
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

INP=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'
OUT=ROOT/'research_outputs/sessionA_isbs_v6_20261106.json'
QUEUE=ROOT/'research_outputs/dart_fetch_queue_isbs_20261107.json'
RAW=ROOT.parent/'data_raw'/'dart_fnltt'
IS={'revenue':['ifrs-full_Revenue'],'operating_profit':['dart_OperatingIncomeLoss','ifrs-full_OperatingIncomeLoss'],
    'net_income':['ifrs-full_ProfitLossAttributableToOwnersOfParent','ifrs-full_ProfitLoss']}
BS={'total_assets':['ifrs-full_Assets'],'total_liabilities':['ifrs-full_Liabilities'],'total_equity':['ifrs-full_Equity']}

def num(v):
    try:return None if v in (None,'','-') else float(str(v).replace(',',''))
    except:return None
def near(a,b,tol=2_000_000): return a is not None and b is not None and abs(float(a)-float(b))<=tol
def load(code,y,q,fs):
    p=RAW/str(code)/f'{y}_{q}_{fs}.json.gz'
    if not p.exists(): return None,str(p)
    try:return json.loads(gzip.decompress(p.read_bytes())),str(p)
    except Exception:return None,str(p)
def accounts(rows,field):
    ids=IS.get(field,BS.get(field,[])); out=[]
    for r in rows or []:
        if r.get('account_id') in ids and r.get('sj_div') in ('IS','CIS','BS'):
            out.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'rcept_no':r.get('rcept_no'),'report_code':r.get('reprt_code') or r.get('report_code'),
                        'thstrm_amount':num(r.get('thstrm_amount')),'thstrm_q_amount':num(r.get('thstrm_q_amount')),'thstrm_add_amount':num(r.get('thstrm_add_amount'))})
    return out
def evidence(code,y,q,fs,field):
    annual,ap=load(code,y,0,fs); rows=accounts(annual,field)
    if q==0 or field in BS:
        for z in rows: z['value']=z['thstrm_amount']; z['raw_basis']='period_end_balance' if field in BS else 'annual_thstrm_amount'
        return rows,{'basis':'period_end_balance' if field in BS else 'annual_thstrm_amount','paths':[ap]}
    cur,cp=load(code,y,q if q<4 else 0,fs)
    currows=accounts(cur,field)
    if q==4:
        q3,qp=load(code,y,3,fs); q3rows=accounts(q3,field); out=[]
        for a in rows:
            b=next((z for z in q3rows if z['account_id']==a['account_id']),None)
            if b and a['thstrm_amount'] is not None and b['thstrm_amount'] is not None:
                z=dict(a,value=a['thstrm_amount']-b['thstrm_amount'],raw_basis='annual_thstrm_amount - Q3_thstrm_amount',paths=[ap,qp],period_start=f'{y}-10-01',period_end=f'{y}-12-31'); out.append(z)
        return out,{'basis':'D-6 annual - Q3 YTD','paths':[ap,qp]}
    out=[]
    for a in currows:
        if a['thstrm_q_amount'] is not None: z=dict(a,value=a['thstrm_q_amount'],raw_basis='thstrm_q_amount')
        elif a.get('report_code') in ('11013','11014'): z=dict(a,value=a['thstrm_amount'],raw_basis='thstrm_amount_3m_by_reprt_code')
        elif a['thstrm_amount'] is not None:
            prev,_=load(code,y,q-1,fs); pr=next((z for z in accounts(prev,field) if z['account_id']==a['account_id']),None)
            if q==1: z=dict(a,value=a['thstrm_amount'],raw_basis='Q1 thstrm_amount')
            elif pr and pr['thstrm_amount'] is not None: z=dict(a,value=a['thstrm_amount']-pr['thstrm_amount'],raw_basis='current thstrm_amount - prior YTD')
            else: continue
        else: continue
        z.update(paths=[cp],period_start=f'{y}-{(q-1)*3+1:02d}-01',period_end=f'{y}-{q*3:02d}-30',raw_basis=z['raw_basis']); out.append(z)
    return out,{'basis':'quarter_3m','paths':[cp]}
def main():
    doc=json.loads(INP.read_text()); keys=doc['areas']['손익·재무상태']['keys']; c=connect_primary_db(readonly=True); rows=[]; queue=[]; counts=Counter(); candidates=[]
    for x in keys:
        code=str(x['stock_code']); y=int(x['year']); q=int(x['quarter']); fs=x['report_type']; f=x['field']; ev,meta=evidence(code,y,q,fs,f); db=x.get('db_value'); fg=x.get('fnguide_value'); nv=x.get('naver_value')
        parent=[z for z in ev if z['account_id']=='ifrs-full_ProfitLossAttributableToOwnersOfParent']; total=[z for z in ev if z['account_id']=='ifrs-full_ProfitLoss']; raw_match=next((z for z in ev if near(z.get('value'),db)),None)
        ext_raw=next((z for z in ev if near(z.get('value'),fg) or near(z.get('value'),nv)),None); nv_fg=near(nv,fg)
        if not ev:
            reason='raw_missing'; detail='DART 원문 파일 또는 기간 계정 없음'; queue.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':f,'paths':meta['paths'],'reason':'RAW_MISSING'})
        elif code.startswith('9'):
            reason='currency_unverified'; detail='9xxxxx 해외상장사 원문 단위·통화 미확인'
        elif f=='net_income' and parent and not near(db,parent[0]['value']):
            reason='CANDIDATE'; detail='정책 기준은 지배주주 귀속 원문; DB가 지배주주 원문과 불일치'; z=dict(x,op='UPDATE',before=db,after=parent[0]['value'],rcept_no=parent[0].get('rcept_no'),account_id=parent[0].get('account_id'),account_nm=parent[0].get('account_nm'),raw_basis=parent[0].get('raw_basis','period-aligned raw'),unit='DART 원문 단위',period_start=f'{y}-01-01',period_end=f'{y}-12-31',source='dart_raw',as_of='2026-11-06'); candidates.append(z)
        elif f=='net_income' and parent and total and raw_match and abs(parent[0]['value']-total[0]['value'])>2_000_000 and ((near(db,parent[0]['value']) and near(fg,total[0]['value'])) or (near(db,total[0]['value']) and near(fg,parent[0]['value']))):
            reason='FNGUIDE_TOTAL_BASIS'; detail='DB와 외부값이 지배주주/연결 전체 원문에 각각 대응'
        elif raw_match and fg is not None and not near(fg,db) and not nv_fg:
            reason='FNGUIDE_ONLY_DIFF'; detail='DB=DART 원문, FnGuide 단독 차이'
        elif raw_match:
            reason='still_unexplained'; detail='DB=DART 원문이나 외부 차이 설명 부족'
        elif ext_raw:
            reason='CANDIDATE'; detail='DB≠정책 기준 DART 원문, 외부값이 원문과 일치'; z=dict(x,op='UPDATE',before=db,after=ext_raw['value'],rcept_no=ext_raw.get('rcept_no'),account_id=ext_raw.get('account_id'),account_nm=ext_raw.get('account_nm'),raw_basis=ext_raw.get('raw_basis'),unit='DART 원문 단위',period_start=f'{y}-01-01',period_end=f'{y}-12-31',source='dart_raw',as_of='2026-11-06'); candidates.append(z)
        else:
            reason='still_unexplained'; detail='DB와 원문 불일치, 외부값도 정책 기준 원문과 불일치'
        rec=dict(x,raw_values=ev,raw_file_paths=meta['paths'],raw_file_exists=bool(ev),db_basis='ledger verification value',raw_basis=meta['basis'],reason_code=reason,reason_detail=detail,db_equals_raw=bool(raw_match),fnguide_matches_raw=bool(ext_raw and fg is not None and near(ext_raw.get('value'),fg),),naver_matches_raw=bool(ext_raw and nv is not None and near(ext_raw.get('value'),nv)))
        rows.append(rec); counts[reason]+=1
    ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); ex=hashlib.sha256(json.dumps([r for r in rows if r['reason_code'] in ('FNGUIDE_TOTAL_BASIS','FNGUIDE_ONLY_DIFF')],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    forced=[r for r in rows if r['stock_code']=='080160']
    rest=[r for r in rows if r not in forced]
    sample=forced[:2]+random.Random(20261106).sample(rest,min(8,len(rest)))
    obj={'mode':'read_only_dry_run','db_writes':0,'fnguide_calls':0,'dart_calls':0,'input_cells':len(rows),'rows':rows,'candidates_dry_run':candidates,'exception_dry_run':[r for r in rows if r['reason_code'] in ('FNGUIDE_TOTAL_BASIS','FNGUIDE_ONLY_DIFF')],'dart_fetch_queue':str(QUEUE.relative_to(ROOT)),'summary':{'counts':dict(counts),'assert_sum':sum(counts.values()),'candidate_hash':ch,'exception_hash':ex,'sample_10':sample,'loader_note':'sessionB_capex_v17.py absent; direct raw gzip parser used'} }
    OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); QUEUE.write_text(json.dumps({'created_from':str(OUT.relative_to(ROOT)),'rows':queue,'count':len(queue),'db_writes':0},ensure_ascii=False,indent=2)+'\n'); print(json.dumps(obj['summary'],ensure_ascii=False)); c.close()
if __name__=='__main__':main()
