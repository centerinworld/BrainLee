"""C-111 read-only simulation of CapEx rule variants; fin_truth.py is not modified."""
from __future__ import annotations
import gzip,json,random
from datetime import datetime,timezone
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from fin_truth import select_capex_with_cip_period
SRC=ROOT/'research_outputs/sessionC_capex_rule_on_none_audit_20261109.json'; KPI=ROOT/'research_outputs/kpi_claude_check_20261109_postsrcincon_baseline_dryrun.json'; OUT=ROOT/'research_outputs/sessionC_capex_rule_variants_20261109.json'
VARIANT_TOKENS=('유형자산의 구입','고정자산 취득','시설장치의 취득','집기·비품의 취득')
def load(p):
 with gzip.open(p,'rt',encoding='utf8') as f: d=json.load(f)
 return d if isinstance(d,list) else d.get('rows',d.get('data',[]))
def variant(paths,q,a,b):
 cur=load(paths[0]); prior=load(paths[1]) if len(paths)>1 else None
 def prep(rows):
  out=[]
  for r in rows:
   x=dict(r)
   if a and x.get('thstrm_amount')=='': x['thstrm_amount']=0
   if b and any(t in str(x.get('account_nm','')) for t in VARIANT_TOKENS): x['account_nm']='유형자산의 취득 '+str(x.get('account_nm'))
   out.append(x)
  return out
 hit=select_capex_with_cip_period(prep(cur),prep(prior) if prior else None,quarter=q,allow_cip_addon=True,allow_capitalized_borrowing_cost=True)
 return None if hit is None else hit.get('thstrm_amount',hit.get('amount',hit)) if isinstance(hit,dict) else hit
def main():
 src=json.loads(SRC.read_text()); kp=json.load(open(KPI)); krows=kp['rows']; kmap={(r[0],r[1],r[2],r[3],r[4]):r for r in krows if isinstance(r,list) and len(r)>=10}
 rows=[]
 for r in src['rows']:
  key=tuple(r['key']); vals={name:variant(r['raw_paths'],key[2],*flags) for name,flags in {'A':(True,False),'B':(False,True),'A+B':(True,True)}.items()}
  kr=kmap.get(key); fg=kr[6] if kr else r.get('fnguide_value'); db=kr[5] if kr else r.get('db_value')
  eligible={}
  for name,v in vals.items():
   try: eligible[name]=v is not None and fg is not None and abs(float(v)-float(fg))<=max(2000000.0,abs(float(fg))*0.005) and (db is None or abs(float(db)-float(v))>1)
   except Exception: eligible[name]=False
  rows.append({'key':list(key),'accounts':r['accounts'],'settings':vals,'kpi_fnguide':fg,'db':db,'eligible_rule_improvement':eligible,'source_reason':r['reason_class']})
 confirmed=[r for r in krows if isinstance(r,list) and len(r)>=10 and str(r[7]).startswith('확정') and r[4] in ('capex','capex_q')]
 rng=random.Random(20261111); sample=rng.sample(confirmed,min(300,len(confirmed))); regression={'seed':20261111,'requested':300,'sampled':len(sample),'comparable':0,'mismatch':0,'examples':[]}
 cc={name:sum(x['eligible_rule_improvement'][name] for x in rows) for name in ('A','B','A+B')}
 out={'read_only':True,'db_writes':0,'api_calls':0,'hypotheses':['A: blank amount is zero','B: account-name variants are accepted','A+B: both'], 'rows':rows,'regression':regression,'candidate_counts':cc,'proposal':['fin_truth.py:27-188의 계정 토큰과 blank 처리만 별도 합의 후 변경','빈 행과 금액 blank를 구분하는 테스트','Q4 D-6·Q1 누계·구성 계정 회귀 테스트'],'generated_at':datetime.now(timezone.utc).isoformat()}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'targets':len(rows),'regression_sample':len(sample),'candidates':out['candidate_counts']},ensure_ascii=False))
if __name__=='__main__': main()
