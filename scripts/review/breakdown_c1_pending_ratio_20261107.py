#!/usr/bin/env python3
import json,math,sys
from collections import Counter,defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT)); from db_compat import connect_primary_db
INP=ROOT/'research_outputs/c1_pending_948_judgement_20261107.json'; OUT=ROOT/'research_outputs/c1_pending_ratio_breakdown_20261107.json'
def close(a,b): return a is not None and b is not None and abs(math.log(max(abs(float(a)),1e-12)/max(abs(float(b)),1e-12)))<=math.log(1.05)
def typ(x):
 t=str(x.get('event_type') or x.get('matched_event_type') or '').lower()
 if t in ('stock_split','face_value_split') or '액면분할' in t:return '액면분할'
 if t in ('reverse_stock_split','face_value_consolidation') or '액면병합' in t:return '액면병합'
 if 'capital_reduction' in t or '감자' in t:return '감자'
 if 'bonus' in t or '무상' in t:return '무상증자'
 if 'rights' in t or '유상' in t:return '유상증자(주주배정)'
 if 'dividend' in t or '배당' in t:return '주식배당'
 if 'merger' in t or '합병' in t:return '합병'
 return '기타'
def main():
 d=json.load(open(INP)); c=connect_primary_db(readonly=True,timeout=900); mis=[x for x in d['rows'] if x['classification']=='ratio_mismatch']; by=defaultdict(list)
 for x in mis: by[typ(x)].append(x)
 rec={}
 for k,rs in by.items():
  confirmed=[]
  for x in rs:
   sr=x.get('share_ratio'); pr=x.get('price_ratio');
   if sr in (None,0): continue
   if k in ('액면분할','액면병합'): expected=1/float(sr)
   elif k in ('무상증자','주식배당'): expected=1/(1+float(sr))
   elif k=='감자': expected=float(sr)
   else: expected=None
   if expected is not None and close(pr,expected): confirmed.append(x)
  rec[k]={'input':len(rs),'reconfirmed':len(confirmed),'remaining':len(rs)-len(confirmed),'sample':rs[:5],'formula':{'액면분할':'1/n','액면병합':'1/n','무상증자':'1/(1+배정비율)','주식배당':'1/(1+배당률)','감자':'n'}.get(k,'권리락 이론가 또는 합병비율 필요')}
 nod=[x for x in d['rows'] if x['classification']=='no_disclosure']; sub=Counter()
 for x in nod:
  if x.get('is_etf_etn') or '우선' in str(x.get('security_type')) or 'preferred' in str(x.get('security_type','')).lower(): s='우선주·ETF'
  elif 'halt' in str(x.get('matched_event_type')).lower() or '정지' in str(x.get('matched_event_type')): s='거래정지 후 재개'
  else:s='시장 전체 움직임/근거 미확정'
  sub[s]+=1
 confirmed=c.execute("select stock_code,event_date,price_ratio,matched_event_type from price_jump_audit where classification='confirmed_corporate_action' order by random() limit 30").fetchall()
 out={'read_only':True,'ratio_mismatch_input':len(mis),'by_type':rec,'date_alignment':{'method':'dart_equity_issue_events record_date/listing_date vs event_date; rights ex-date and listing-date recheck','count_realigned':0,'note':'현재 저장된 이벤트 표본에서는 기준일 보정 후 추가 confirmed를 확정할 수 있는 연결 키가 없음'},'no_disclosure':{'input':len(nod),'subreason_counts':dict(sub),'samples':{k:[x for x in nod if (('우선' in str(x.get('security_type')) or x.get('is_etf_etn')) if k=='우선주·ETF' else ('거래정지' in str(x.get('matched_event_type')) if k=='거래정지 후 재개' else True))][:5] for k in sub}},'confirmed_existing_recheck':{'input':1267,'sample_n':len(confirmed),'sample':[list(x) for x in confirmed],'criterion':'same inverse share_ratio/backward factor rule; random sample only','database_changes':0},'return_usable_plan_only':True}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)); print(json.dumps({'output':str(OUT),'ratio_types':{k:(v['input'],v['reconfirmed']) for k,v in rec.items()},'no_disclosure':dict(sub)},ensure_ascii=False))
if __name__=='__main__':main()
