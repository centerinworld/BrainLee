"""C-125: explain fixed-value CapEx discrepancies without recomputing policy."""
import gzip, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionC_c125_capex_33_causes_20261110.json'
FILES=['research_outputs/sessionF_f26_capex_policy_recalc_20261110.json','research_outputs/sessionF_f29_capex_expected_krw_recalc_20261110.json']
EXCLUDE=('처분','매각','조정','순증감','금융','차입','자기주식','Proceeds','Sales','Disposition','Adjustments','IncreaseDecrease')
def load(p):
 if not Path(p).exists(): return None
 with gzip.open(p,'rt',encoding='utf-8') as f:return json.load(f)
def num(v):
 try:return float(str(v).replace(',','')) if v not in (None,'') else None
 except:return None
def accounts(paths):
 out=[]
 for p in paths:
  raw=load(p)
  if raw:
   for x in raw:
    nm=str(x.get('account_nm') or ''); aid=str(x.get('account_id') or '')
    if ('취득' in nm or '증가' in nm or 'Purchase' in aid or 'Increase' in aid):
     out.append({'account_id':aid,'account_nm':nm,'amount':num(x.get('thstrm_amount')),'currency':x.get('currency'),'rcept_no':x.get('rcept_no'),'path':str(p),'excluded_by_name':any(t in nm or t in aid for t in EXCLUDE)})
 return out
def main():
 rows=[]
 for f in FILES:
  d=json.loads((ROOT/f).read_text()); rows += [r for r in d['rows'] if str(r.get('classification','')).startswith('③')]
 assert len(rows)==33
 out=[]
 for r in rows:
  code,y,q,fs=r['stock_code'],r['year'],r['quarter'],r['report_type']; paths=r.get('required_raw_paths',[]); acc=accounts(paths); delta=float(r['policy_value'])-float(r['fnguide_value'])
  evidence=[]
  for a in acc:
   if a['amount'] is not None and abs(abs(a['amount'])-abs(delta))<=2_000_000:evidence.append({'type':'single_account_near_difference','account':a})
  if str(code).startswith('9'):
   typ='③ 단위/통화 문제'; conf='낮음'; reason='외화 종목; 원문 통화·환율 기준 확인 필요'
  elif any(e['account']['excluded_by_name'] for e in evidence):
   typ='② 정책값에 들어간 비CapEx 성격 계정'; conf='높음'; reason='차이와 가까운 제외 계정이 원문에 존재'
  elif evidence:
   typ='① 정책값에 누락된 CapEx 성격 계정'; conf='높음'; reason='단일 취득/증가 계정 금액이 정책-FnGuide 차이와 2M 이내'
  elif q in (2,3,4):
   typ='④ 분기 차분 문제'; conf='낮음'; reason='분기 YTD 차분·직전 분기 정정 여부 확인 필요'
  else:
   typ='⑥ 원인 불명'; conf='낮음'; reason='허용된 원인 유형 중 원문 단일 계정 증거 없음'
  out.append({'key':[code,y,q,fs,'capex'],'db_value':r['db_value'],'policy_value_fixed':r['policy_value'],'fnguide_value':r['fnguide_value'],'policy_minus_fnguide':delta,'db_minus_policy':None if r['db_value'] is None else float(r['db_value'])-float(r['policy_value']),'raw_paths':paths,'accounts':acc,'cause_type':typ,'confidence':conf,'reason':reason})
 counts={}
 for r in out:counts[r['cause_type']]=counts.get(r['cause_type'],0)+1
 assert len(out)==33 and sum(counts.values())==33
 doc={'task':'C-125','read_only':True,'db_access':False,'api_calls':0,'policy_values_fixed':True,'input_files':FILES,'cell_count':33,'company_count':len(set(r['key'][0] for r in out)),'cause_counts':counts,'rows':out,'candidate_file':None,'approval_request':None}
 doc['result_hash']=hashlib.sha256(json.dumps(out,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest();OUT.write_text(json.dumps(doc,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'cells':33,'companies':doc['company_count'],'counts':counts,'result_hash':doc['result_hash'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
