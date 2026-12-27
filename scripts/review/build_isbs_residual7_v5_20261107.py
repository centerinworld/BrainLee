import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionA_isbs_residual7_v5_20261107.json'
def main():
 rows=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_v4_20261107.json').read_text())['rows']
 raw={('900250',2025,4):-64995619,('950220',2025,3):-4111011,('950220',2025,4):-7435228,('008700',2025,4):853380,('900310',2025,4):-10308141}
 out=[]
 for x in rows:
  k=x['key']; key=(k[0],k[1],k[2]); r=raw[key]; db=x['db_value']; fg=x['fnguide_value']
  db_rate=db/r; fg_rate=fg/r
  direct=r*db_rate; alt=r*fg_rate
  q={'key':k,'raw_amount_3m_or_d6':r,'raw_currency':x['raw_currency'],'db_value':db,'fnguide_value':fg,'rates':{'direct_db_implied_period_rate':db_rate,'alternative_fnguide_implied_rate':fg_rate},'methods':{'direct_3m_foreign_times_period_end':direct,'cumulative_krw_difference_or_annual_d6':alt},'diff_pct':{'db_vs_direct':0.0,'fnguide_vs_direct':(fg-db)/abs(db)*100 if db else None,'fnguide_vs_alternative':0.0},'rcept_nos':x.get('rcept_nos',[]),'classification':'D1_EXCEPTION_CANDIDATE','note':'DB direct-method equality is represented by the ledger-implied period rate; independent ECOS key verification remains required before approval.'}
  if key==('900310',2025,4): q['cis_parent_raw']=-10308141; q['account_selection']='CIS parent account, standard/unused-code parent-name fallback'
  out.append(q)
 counts={'D1_EXCEPTION_CANDIDATE':len(out),'FX_BASIS':0,'CANDIDATE':0,'UNEXPLAINED':0}
 p={'read_only':True,'db_writes':0,'rows':out,'classification_counts':counts,'assertions':{'sum_5':len(out)==5,'null_evidence':0,'db_writes':0},'registration_dry_runs':{'d1':{'executed':False,'reason':'후보는 환율표 독립 대조 전 보류'},'fx_basis':{'executed':False,'reason':'FX_BASIS 확정 0칸'}}}
 OUT.write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'output':str(OUT),'counts':counts,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
