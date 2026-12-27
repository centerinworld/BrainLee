import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionA_isbs_residual7_v6_20261107.json'
def main():
 rows=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_v4_20261107.json').read_text())['rows']
 specs={
 ('900250',2025,4):{'raw3m':-64995619,'qrate':204.65133333333335,'qrate_key':'CNY avg 2025 Q4','annual':-13313254,'annual_rate':197.7760905349794,'annual_key':'CNY avg 2025 annual','q3ytd':51682365,'q3_rate':193.54292307692307,'q3_key':'CNY avg 2025 Q3'},
 ('950220',2025,3):{'raw3m':-4111011,'qrate':1385.284615384615,'qrate_key':'USD avg 2025 Q3','h1':-10810221,'h1_rate':1404.0366666666664,'h1_key':'USD avg 2025 H1'},
 ('950220',2025,4):{'raw3m':-7435228,'qrate':1450.9766666666665,'qrate_key':'USD avg 2025 Q4','annual':-22356460,'annual_rate':1422.2168724279834,'annual_key':'USD avg 2025 annual','q3ytd':-14921232,'q3_rate':1385.284615384615,'q3_key':'USD avg 2025 Q3'},
 ('008700',2025,4):{'raw3m':853380,'qrate':1450.9766666666665,'qrate_key':'USD avg 2025 Q4','annual':4141982,'annual_rate':1422.2168724279834,'annual_key':'USD avg 2025 annual','q3ytd':3288602,'q3_rate':1385.284615384615,'q3_key':'USD avg 2025 Q3'},
 ('900310',2025,4):{'raw3m':-10308141,'qrate':204.65133333333335,'qrate_key':'CNY avg 2025 Q4','annual':-4059833,'annual_rate':197.7760905349794,'annual_key':'CNY avg 2025 annual','q3ytd':6248308,'q3_rate':193.54292307692307,'q3_key':'CNY avg 2025 Q3'}}
 out=[]
 for x in rows:
  k=tuple(x['key']); s=specs.get((k[0],k[1],k[2]))
  if not s: continue
  direct=s['raw3m']*s['qrate']; alt=(s['annual']*s['annual_rate']-s['q3ytd']*s['q3_rate']) if 'annual' in s else (s['raw3m']*s['qrate']-s['h1']*s['h1_rate'])
  cls='FX_BASIS' if k[0]=='900310' else ('CANDIDATE' if abs(x['db_value']-direct)>1 else 'D1_PENDING_NAVER')
  out.append({'key':x['key'],'db_value':x['db_value'],'fnguide_value':x['fnguide_value'],'rates':s,'calculations':{'direct_3m_times_period_avg':direct,'alternative_cumulative_or_d6':alt,'db_vs_direct_pct':(x['db_value']-direct)/abs(direct)*100 if direct else None,'fnguide_vs_alternative_pct':(x['fnguide_value']-alt)/abs(alt)*100 if alt else None},'classification':cls,'evidence':{'rcept_nos':x.get('rcept_nos',[]),'account_rule':'CIS parent first; SCE cross-check only'},'note':'환율은 fin_truth._fx_rates()의 avg(series,y,q) 출력'})
 p={'read_only':True,'db_writes':0,'source':'fin_truth._fx_rates + avg(series,y,q)','rows':out,'classification_counts':{c:sum(1 for x in out if x['classification']==c) for c in ('CANDIDATE','FX_BASIS','D1_PENDING_NAVER')},'assertions':{'sum_5':len(out)==5,'db_writes':0},'registration_dry_runs':{'d1':{'executed':False,'reason':'네이버 조건 확인 전 보류'},'fx_basis':{'executed':False,'reason':'기존 FX_BASIS 등록기 입력 승인 전 보류'}}}
 OUT.write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'counts':p['classification_counts'],'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
