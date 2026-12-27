"""IS/BS v7: DART column semantics and annual restatement policy."""
import gzip,json,sys,hashlib,random
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

INP=ROOT/'research_outputs/kpi_unresolved_keys_field_verif_20261106_062941.json'; V6=ROOT/'research_outputs/sessionA_isbs_v6_20261106.json'; OUT=ROOT/'research_outputs/sessionA_isbs_v7_20261106.json'; QUEUE=ROOT/'research_outputs/dart_fetch_queue_isbs_20261107.json'; RAW=ROOT.parent/'data_raw'/'dart_fnltt'
IS={'revenue':['ifrs-full_Revenue'],'operating_profit':['dart_OperatingIncomeLoss','ifrs-full_OperatingIncomeLoss'],'net_income':['ifrs-full_ProfitLossAttributableToOwnersOfParent','ifrs-full_ProfitLoss']}
BS={'total_assets':['ifrs-full_Assets'],'total_liabilities':['ifrs-full_Liabilities'],'total_equity':['ifrs-full_Equity']}
def num(v):
 try:return None if v in (None,'','-') else float(str(v).replace(',',''))
 except:return None
def near(a,b,tol=2_000_000):return a is not None and b is not None and abs(float(a)-float(b))<=tol
def near_external(a,b):return a is not None and b is not None and (abs(float(a)-float(b))<=2_000_000 or abs(float(a)-float(b))/max(abs(float(b)),1.0)<=0.02)
def load(code,y,q,fs):
 p=RAW/str(code)/f'{y}_{q}_{fs}.json.gz'
 if not p.exists():return None,str(p)
 try:return json.loads(gzip.decompress(p.read_bytes())),str(p)
 except:return None,str(p)
def rows_for(rows,f):
 ids=IS.get(f,BS.get(f,[])); out=[]
 for r in rows or []:
  if r.get('account_id') in ids and r.get('sj_div') in ('IS','CIS','BS'):
   out.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'rcept_no':r.get('rcept_no'),'report_code':r.get('reprt_code') or r.get('report_code'),'thstrm_amount':num(r.get('thstrm_amount')),'thstrm_add_amount':num(r.get('thstrm_add_amount')),'frmtrm_amount':num(r.get('frmtrm_amount')),'frmtrm_q_amount':num(r.get('frmtrm_q_amount'))})
 return out
def evidence(code,y,q,fs,f):
 annual,ap=load(code,y,0,fs); a=rows_for(annual,f); paths=[ap]
 if q==0:
  nxt,np=load(code,y+1,0,fs)
  for z in a:z['value']=next((r['frmtrm_amount'] for r in rows_for(nxt,f) if r['account_id']==z['account_id'] and r['frmtrm_amount'] is not None),z['thstrm_amount']); z['raw_basis']='next_year_frmtrm_amount' if nxt else 'annual_thstrm_amount'; z['paths']=[ap,np] if nxt else [ap]
  return a,{'basis':'annual_policy','paths':paths}
 if f in BS:
  cur,cp=load(code,y,q if q<4 else 0,fs); out=rows_for(cur,f); [z.update(value=z['thstrm_amount'],raw_basis='quarter_end_balance',paths=[cp]) for z in out]; return out,{'basis':'period_end_balance','paths':[cp]}
 if q==4:
  for z in a:
   if 'value' not in z: z['value']=z['thstrm_amount']; z['raw_basis']='annual_thstrm_amount'
  q3,qp=load(code,y,3,fs); q3r=rows_for(q3,f); out=[]
  for z in a:
   b=next((r for r in q3r if r['account_id']==z['account_id']),None)
   if b and z.get('value') is not None and b['thstrm_add_amount'] is not None: zz=dict(z,value=z['value']-b['thstrm_add_amount'],raw_basis='annual_policy_value - Q3_thstrm_add_amount',paths=[ap,qp]); out.append(zz)
  return out,{'basis':'D-6 annual - Q3 cumulative','paths':[ap,qp]}
 cur,cp=load(code,y,q,fs); cr=rows_for(cur,f); out=[]
 for z in cr:
  if y<=2022:
   nxt,np=load(code,y+1,q,fs); nr=rows_for(nxt,f); v=next((r['frmtrm_q_amount'] for r in nr if r['account_id']==z['account_id'] and r['frmtrm_q_amount'] is not None),z['thstrm_amount']); basis='next_year_frmtrm_q_amount' if nxt else 'thstrm_amount'
  else:v=z['thstrm_amount']; basis='thstrm_amount_3m_first_report'
  zz=dict(z,value=v,raw_basis=basis,paths=[cp]); out.append(zz)
 return out,{'basis':'quarter_3m_policy','paths':[cp]}
def main():
 doc=json.loads(INP.read_text()); keys=doc['areas']['손익·재무상태']['keys']; old=json.loads(V6.read_text()); oldmap={(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']):r['reason_code'] for r in old['rows']}; c=connect_primary_db(readonly=True); out=[]; queue=[]; counts=Counter(); candidates=[]
 for x in keys:
  code=str(x['stock_code']); y=int(x['year']); q=int(x['quarter']); fs=x['report_type']; f=x['field']; ev,meta=evidence(code,y,q,fs,f); db=x.get('db_value'); fg=x.get('fnguide_value'); nv=x.get('naver_value'); parent=[z for z in ev if z['account_id']=='ifrs-full_ProfitLossAttributableToOwnersOfParent']; total=[z for z in ev if z['account_id']=='ifrs-full_ProfitLoss']; raw=next((z for z in ev if near(z.get('value'),db)),None); policy=parent[0] if f=='net_income' and parent else (ev[0] if ev else None); ext_total=next((z for z in total if near_external(z.get('value'),fg) or near_external(z.get('value'),nv)),None); nv_fg=near(nv,fg)
  if not ev: reason='raw_missing'; detail='DART 원문 파일 또는 정책 기간 계정 없음'; queue.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':f,'paths':meta['paths'],'reason':'RAW_MISSING'})
  elif code.startswith('9'):reason='currency_unverified';detail='9xxxxx 해외상장사 통화·단위 미검증'
  elif f=='net_income' and parent and total and near(db,parent[0]['value']) and ext_total and near_external(fg,ext_total['value']):reason='FNGUIDE_TOTAL_BASIS';detail='DB=지배주주 원문, FnGuide=연결 전체 원문(상대 2% 이내)'
  elif policy and not near(db,policy['value']):
   reason='CANDIDATE';detail='DB≠정책 기준 DART 원문'; candidates.append(dict(x,op='UPDATE',before=db,after=policy['value'],rcept_no=policy.get('rcept_no'),account_id=policy.get('account_id'),account_nm=policy.get('account_nm'),raw_basis=policy.get('raw_basis'),raw_paths=policy.get('paths'),unit='DART 원문 단위',period_start=f'{y}-01-01',period_end=f'{y}-12-31',source='dart_raw',as_of='2026-11-06'))
  elif raw and fg is not None and not near(fg,db) and not nv_fg:reason='FNGUIDE_ONLY_DIFF';detail='DB=DART 원문, FnGuide 단독 차이'
  elif raw:reason='still_unexplained';detail='원문 일치 또는 정책값 일치만으로 외부 차이 설명 불충분'
  else:reason='still_unexplained';detail='정책 원문과 DB·외부값의 관계 불명'
  rec=dict(x,raw_values=ev,raw_file_paths=meta['paths'],raw_file_exists=bool(ev),db_basis='financial_field_verification db_value',raw_basis=meta['basis'],reason_code=reason,reason_detail=detail,db_equals_raw=bool(raw),policy_raw_value=(policy.get('value') if policy else None)); out.append(rec); counts[reason]+=1
 cross=Counter();
 for r in out:
  key=(r['stock_code'],r['year'],r['quarter'],r['report_type'],r['field']); cross[f"{oldmap.get(key,'NEW')}→{r['reason_code']}"]+=1
 ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); eh=hashlib.sha256(json.dumps([r for r in out if r['reason_code'] in ('FNGUIDE_TOTAL_BASIS','FNGUIDE_ONLY_DIFF')],ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); forced=[r for r in out if r['stock_code']=='080160']; rest=[r for r in out if r not in forced]; sample=forced+random.Random(20261106).sample(rest,min(8,len(rest)))
 obj={'mode':'read_only_dry_run','db_writes':0,'fnguide_calls':0,'dart_calls':0,'input_cells':len(out),'rows':out,'candidates_dry_run':candidates,'exception_dry_run':[r for r in out if r['reason_code'] in ('FNGUIDE_TOTAL_BASIS','FNGUIDE_ONLY_DIFF')],'crosswalk_v6':dict(cross),'dart_fetch_queue':str(QUEUE.relative_to(ROOT)),'summary':{'counts':dict(counts),'assert_sum':sum(counts.values()),'candidate_hash':ch,'exception_hash':eh,'sample_10_plus_080160':sample,'loader_note':'sessionB_capex_v17.py absent; direct raw parser used'} }
 OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); QUEUE.write_text(json.dumps({'created_from':str(OUT.relative_to(ROOT)),'rows':queue,'count':len(queue),'db_writes':0},ensure_ascii=False,indent=2)+'\n'); print(json.dumps(obj['summary'],ensure_ascii=False)); c.close()
if __name__=='__main__':main()
