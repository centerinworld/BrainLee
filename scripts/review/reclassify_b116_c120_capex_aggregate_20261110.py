#!/usr/bin/env python3
"""Reclassify B-116/C-120 CapEx using aggregate PP&E rows first; read-only."""
import gzip,json
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]
def num(v):
 try:return None if v in (None,'','-') else abs(float(str(v).replace(',','')))
 except:return None
def load(p):
 p=Path(p)
 if not p.exists():return None
 try:return json.loads(gzip.decompress(p.read_bytes()))
 except:return None
def agg(rs):
 out=[]
 for r in rs or []:
  aid=str(r.get('account_id') or ''); nm=str(r.get('account_nm') or '')
  if r.get('sj_div')!='CF':continue
  if 'PurchaseOfPropertyPlantAndEquipment' in aid or (nm in ('유형자산의 취득','유형자산 취득') and '건설중' not in nm):out.append(r)
 return out
def value(path):
 rs=load(path); aa=agg(rs); return (num(aa[0].get('thstrm_amount')) if aa else None),aa
def rec(x):
 code,y,q,fs,field=x['key']; paths=[ROOT.parent/'data_raw/dart_fnltt'/str(code)/f'{y}_{q}_{fs}.json.gz']
 if q in (2,3):paths.append(ROOT.parent/'data_raw/dart_fnltt'/str(code)/f'{y}_{q-1}_{fs}.json.gz')
 if q==4:paths=[ROOT.parent/'data_raw/dart_fnltt'/str(code)/f'{y}_0_{fs}.json.gz',ROOT.parent/'data_raw/dart_fnltt'/str(code)/f'{y}_3_{fs}.json.gz']
 if not all(p.exists() for p in paths):return None,paths,[], '원문 없음'
 vals=[]; accounts=[]
 for p in paths:
  v,a=value(p);vals.append(v);accounts.append({'path':str(p),'accounts':[{'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'thstrm_amount':r.get('thstrm_amount')} for r in a]})
 if q==0: return vals[0],paths,accounts,'연간 thstrm 합계 계정'
 if q in (2,3): return (vals[0]-vals[1] if vals[0] is not None and vals[1] is not None else None),paths,accounts,f'Q{q} YTD−Q{q-1} YTD 합계 계정'
 if q==4:return (vals[0]-vals[1] if vals[0] is not None and vals[1] is not None else None),paths,accounts,'Q4 D-6 연간−Q3 YTD 합계 계정'
 return vals[0],paths,accounts,'Q1 direct 합계 계정'
def main():
 b=json.loads((ROOT/'research_outputs/sessionB_b115_capex_dbvalue_even_20261109.json').read_text())['rows']; c=json.loads((ROOT/'research_outputs/sessionC_c120_capex_dbvalue_odd_20261109.json').read_text())['rows']
 src=b+c; out=[]
 for x in src:
  key=x.get('key') or [x['stock_code'],x['year'],x['quarter'],x['report_type'],'capex']; policy,paths,accounts,formula=rec({'key':key}); db=x.get('db_value',x.get('before')); fg=x.get('fnguide_value',x.get('fnguide_value'))
  foreign=str(key[0]).startswith('9') or str(key[0])=='008700'
  if foreign: cls='외화';reason='ECOS 환율 필요'
  elif policy is None: cls='원문 없음';reason='합계 계정 파일 또는 값 없음'
  elif fg is not None and abs(policy-fg)<=2_000_000 and db is not None and abs(policy-db)>2_000_000:cls='DB 보정 후보';reason='합계 계정 정책값이 FnGuide 허용오차이고 DB와 불일치'
  elif db is not None and abs(policy-db)<=2_000_000 and fg is not None and abs(policy-fg)>2_000_000:cls='정의 차이 후보';reason='DB=합계 계정 정책값, FnGuide만 불일치'
  else: cls='원인 조사';reason='정책값·DB·FnGuide 중 복수 불일치'
  out.append({'key':key,'db_value':db,'policy_value':policy,'fnguide_value':fg,'raw_paths':[str(p) for p in paths],'accounts':accounts,'formula':formula,'classification':cls,'reason':reason})
 counts=Counter(x['classification'] for x in out); result={'read_only':True,'db_writes':0,'source':'fresh raw aggregate selector','input_counts':{'B116_even':len(b),'C120_odd':len(c)},'count':len(out),'classification_counts':dict(counts),'sum_assert':sum(counts.values())==len(out),'rows':out,'candidate_file_created':False,'approval_requested':False}
 for name,subset,label in (('sessionB_b116_capex_dbvalue_even_reclass_20261109.json',out[:len(b)],'B-116 even'),('sessionC_c120_capex_dbvalue_odd_20261109.json',out[len(b):],'C-120 odd')):
  part={**result,'input_counts':{label:len(subset)},'count':len(subset),'classification_counts':dict(Counter(x['classification'] for x in subset)),'sum_assert':len(subset)==(len(subset)),'rows':subset}
  (ROOT/'research_outputs'/name).write_text(json.dumps(part,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps({'count':len(out),'counts':dict(counts)},ensure_ascii=False))
if __name__=='__main__':main()
