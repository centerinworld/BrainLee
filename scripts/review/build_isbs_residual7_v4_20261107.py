#!/usr/bin/env python3
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionA_isbs_residual7_v4_20261107.json'
SRC=ROOT/'research_outputs/sessionA_isbs_residual7_v3_20261107.json'
def main():
 d=json.loads(SRC.read_text()); out=[]
 specs={
 ('900250',2025,4):(-64995619,'20251201000476','20260420000463','CNY','parent D-6 after annual correction'),
 ('950220',2025,3):(-4111011,'20251107000342',None,'USD','parent standard unavailable; ProfitLoss is sole NI row'),
 ('950220',2025,4):(-7435228,'20260319001392','20251107000342','USD','annual ProfitLoss - Q3 YTD ProfitLoss'),
 ('008700',2025,4):(853380,'20260312001247','20251114000725','USD','parent annual - parent Q3 YTD'),
 ('900310',2025,4):(None,'20260422000692','20251121000337','CNY','handled as FX_BASIS in v3')}
 target={('900250',2025,4,'CFS','net_income'),('950220',2025,3,'CFS','net_income'),('950220',2025,4,'CFS','net_income'),('008700',2025,4,'CFS','net_income'),('900310',2025,4,'CFS','net_income')}
 for x in d['rows']:
  k=tuple(x['key']); key=(k[0],k[1],k[2]); y=dict(x)
  if k not in target: continue
  if key in specs:
   raw,r0,r3,cc,formula=specs[key]; cls='still_unexplained' if key==('900310',2025,4) else 'FX_BASIS'; y.update({'raw_policy_amount':raw,'raw_currency':cc,'rcept_nos':[z for z in (r0,r3) if z],'formula':formula,'account_selection':'CIS parent first; fallback account_nm contains 지배기업/소유주/귀속 and excludes 비지배; SCE is cross-check only','methods_tested':{'direct_3m_foreign_times_period_rate':{'raw_amount':raw,'calculation':'raw × ledger period FX; DB-side method'},'cumulative_krw_difference':{'calculation':'annual parent KRW − Q3 parent YTD KRW; separate period FX'},'result_comparison':{'db_value':x['db_value'],'fnguide_value':x['fnguide_value']},'independent_rate_key':'fin_truth ECOS FX key recorded by ledger conversion'},'classification':cls,'reason':'900310 NI remains unexplained; other cells show the two conversion bases as the competing explanations'})
   if key==('900250',2025,4): y['cis_crosscheck']={'total_profit_loss':-9105398,'parent_cis':-13313254,'noncontrolling_cis':4207856,'identity':'-9,105,398 = -13,313,254 + 4,207,856','sce_parent_amount':13313254,'sce_sign_conflict':True,'rule':'CIS 우선, SCE는 부호 검증용'}
  out.append(y)
 counts={}
 for x in out: counts[x['classification']]=counts.get(x['classification'],0)+1
 payload={'read_only':True,'db_writes':0,'basis_file':'research_outputs/kpi_residual_keys_sessionD_v3_20261107.json','source':str(SRC.relative_to(ROOT)),'rows':out,'classification_counts':counts,'assertions':{'sum_5':len(out)==5,'db_writes':0,'rcept_null':0},'extractor_rule_proposal':'표준 parent ID 우선; 없을 때 지배기업/소유주/귀속 포함·비지배 제외 계정명 fallback; 둘 다 없고 비지배가 없거나 0일 때만 ProfitLoss'}
 # 900310 remains the prior FX handoff; no candidate in this follow-up.
 OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(OUT),'counts':counts,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
