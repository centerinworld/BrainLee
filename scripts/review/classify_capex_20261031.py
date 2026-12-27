#!/usr/bin/env python3
"""Reproduce the approved CapEx classification; read-only, no DB writes."""
import json,sys
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fin_truth
INP=ROOT/'research_outputs/field_verif_20261030_211454_baseline_dryrun.json'
OUT=ROOT/'research_outputs/capex_classification_20261031.json'
def near(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=2_000_000
def main():
 src=json.loads(INP.read_text())['rows']; out=[]; stats=Counter()
 for r in src:
  if len(r)<9 or r[4]!='capex' or r[8] not in ('원인 조사','미확인(DB 없음)'): continue
  code,y,q,fs=str(r[0]),int(r[1]),int(r[2]),r[3]; db,fg=r[5],r[6]; col=r[15] if len(r)>15 else 'capex'
  kind='is_quarter' if col=='capex_q' and q!=4 else ('is_derived_q4' if col=='capex_q' else ('is_annual' if q==0 else 'is_quarter'))
  exp=fin_truth.expected_financial_fnguide_basis(code,y,q,fs,'capex',kind)
  if near(db,fg): cls='DB_EQ_FG 유지'; stats['유지']+=1
  elif exp is None: cls='기대값 없음'; stats['기대값 없음']+=1
  elif near(exp,fg): cls='기대값≈FG 정정'; stats['정정']+=1
  else: cls='기대값≠FG'; stats['기대값≠FG']+=1
  out.append({'stock_code':code,'year':y,'quarter':q,'report_type':fs,'field':'capex','compared_column':col,'db_value':db,'expected_value':exp,'fnguide_value':fg,'classification':cls,'difference_rate':None if db is None or fg in (None,0) else (float(db)-float(fg))/abs(float(fg))})
 obj={'read_only':True,'db_writes':0,'source':str(INP),'rows':out,'summary':dict(stats)};OUT.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'rows':len(out),**dict(stats),'output':str(OUT)},ensure_ascii=False))
if __name__=='__main__':main()
