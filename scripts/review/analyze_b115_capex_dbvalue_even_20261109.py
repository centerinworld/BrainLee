#!/usr/bin/env python3
"""B-115 read-only raw-file audit; no DB/API access and no candidate output."""
import gzip,json,re
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]; RAW=ROOT.parent/'data_raw/dart_fnltt'
SRC=ROOT/'research_outputs/sessionA_capex_dbvalue46_reconciliation_20261109.json'; KPI=ROOT/'research_outputs/kpi_claude_check_20261109_postfill4_baseline_dryrun.json'
def n(v):
 try:return None if v in (None,'','-') else abs(float(str(v).replace(',','')))
 except:return None
def load(p):
 if not p.exists():return None
 try:return json.loads(gzip.decompress(p.read_bytes()))
 except:return None
def rows(rs):
 return [r for r in (rs or []) if r.get('sj_div')=='CF' and any(t in str(r.get('account_nm')) for t in ('유형자산','건설중인자산','토지','건물','구축물','기계','차량','비품','집기','시설장치')) and any(t in str(r.get('account_nm')) for t in ('취득','증가','구입')) and not any(t in str(r.get('account_nm')) for t in ('무형','투자부동산','사용권','금융','보증금','처분'))]
def main():
 src=json.loads(SRC.read_text())['rows']; keys=sorted(src,key=lambda x:tuple(x['key']))[::2]; krows={tuple(str(v) for v in r[:5]):r for r in json.loads(KPI.read_text())['rows']}; out=[]
 for x in keys:
  code,y,q,fs,field=x['key']; key=tuple(map(str,(code,y,q,fs,field))); kr=krows.get(key); db=x.get('db_value') if x.get('db_value') is not None else (kr[5] if kr else None); fg=x.get('fnguide_value') if x.get('fnguide_value') is not None else (kr[6] if kr else None); foreign=str(code).startswith('9') or str(code)=='008700'; paths=[RAW/str(code)/f'{y}_{q}_{fs}.json.gz'];
  if q in (2,3):paths.append(RAW/str(code)/f'{y}_{q-1}_{fs}.json.gz')
  if q==4:paths += [RAW/str(code)/f'{y}_0_{fs}.json.gz',RAW/str(code)/f'{y}_3_{fs}.json.gz']
  exists=[p.exists() for p in paths]; acc=[]; policy=None; reason=''
  if foreign: cls='외화(FX 담당)'; reason='ECOS 환율 필요'
  elif not all(exists): cls='원문 없음'; reason='필요 파일 미존재'
  else:
   loaded=[rows(load(p)) for p in paths]; acc=[{'path':str(p),'accounts':[{'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'thstrm_amount':r.get('thstrm_amount'),'thstrm_q_amount':r.get('thstrm_q_amount')} for r in rr]} for p,rr in zip(paths,loaded)]
   vals=[n(r.get('thstrm_amount')) for r in loaded[0]]
   policy=sum(v for v in vals if v is not None) if vals else None; reason='당기 thstrm_amount; 구성 계정 합산(합계 계정 우선 판정 필요)'
   if policy is None: cls='원문 없음'
   elif abs(policy-(db or 0))<=2_000_000 and fg is not None and abs(policy-fg)<=2_000_000 and abs(policy-(db or 0))>0: cls='DB 보정 후보'
   elif abs(policy-(db or 0))<=2_000_000 and fg is not None and abs(policy-fg)>2_000_000: cls='정의 차이 후보'
   else: cls='원인 조사'
  out.append({'key':list(x['key']),'db_value':db,'fnguide_value':fg,'kpi_column':kr[15] if kr else x.get('compared_column'),'raw_paths':[str(p) for p in paths],'raw_exists':exists,'policy_value':policy,'db_policy_diff':None if policy is None or db is None else policy-db,'policy_fnguide_diff':None if policy is None or fg is None else policy-fg,'classification':cls,'reason':reason,'accounts':acc})
 counts=Counter(r['classification'] for r in out); result={'read_only':True,'db_writes':0,'selection':'sorted key even indices 0,2,...','count':len(out),'classification_counts':dict(counts),'sum_assert':sum(counts.values())==len(out),'rows':out,'candidate_file_created':False,'approval_requested':False}
 (ROOT/'research_outputs/sessionB_b115_capex_dbvalue_even_20261109.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
 print(json.dumps(result,ensure_ascii=False,indent=2)); return result
if __name__=='__main__': main()
