"""Read-only CapEx candidates using the approved DART PPE-acquisition basis."""
import json, sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
import fin_truth

def near(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=max(2_000_000,abs(float(b))*0.005)
def main():
 src=json.loads((ROOT/'research_outputs/field_verif_20261030_211454_baseline_dryrun.json').read_text())['rows']
 c=connect_primary_db(readonly=True,timeout=900); out=[]; stats=Counter()
 for r in src:
  if r[4]!='capex' or r[8] not in ('원인 조사','미확인(DB 없음)'): continue
  code,y,q,fs,db,fg=str(r[0]),int(r[1]),int(r[2]),r[3],r[5],r[6]
  col=r[15] if len(r)>15 else 'capex'; kind='is_quarter' if col=='capex_q' and q!=4 else ('is_derived_q4' if col=='capex_q' else ('is_annual' if q==0 else 'is_quarter'))
  exp=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,'capex',kind)
  if exp is None: stats['EXPECTED_NONE']+=1; continue
  if near(db,fg): stats['DB_EQ_FG']+=1; continue
  if not near(exp,fg): stats['EXPECTED_NE_FG']+=1; continue
  hit=c.execute("SELECT id,quarter,is_annual,capex,capex_q FROM cash_flow_data WHERE stock_code=%s AND year=%s AND quarter=%s AND report_type=%s ORDER BY id",(code,y,q,fs)).fetchall()
  for rid,rq,ann,cur,cq in hit:
   field='capex_q' if col=='capex_q' else 'capex'; current=cq if field=='capex_q' else cur
   out.append({'id':int(rid),'table':'cash_flow_data','stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':field,'current_value':current,'correction_value':float(fg),'row_kind':kind,'group_key':f'cash_flow_data|{code}|{y}|{fs}|capex','source':'fnguide_basis_capex_ppe','compared_column':col})
 stats['candidates']=len(out)
 obj={'read_only':True,'db_writes':0,'definition':'DART 현금흐름표 유형자산의 취득(capex_ppe)','rows':out,'summary':dict(stats)}
 p=ROOT/'research_outputs/capex_fnguide_basis_candidates_20261031.json'; p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n'); print(json.dumps(obj['summary'],ensure_ascii=False))
if __name__=='__main__': main()
