#!/usr/bin/env python3
import json
from collections import Counter, defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'research_outputs/ofs_q4_annual_audit_20261107.json'
OUT=ROOT/'research_outputs/ofs_q4_annual_breakdown_20261107.json'
T=2_000_000.0
def close(a,b): return a is not None and b is not None and abs(float(a)-float(b))<=T
def main():
 d=json.loads(SRC.read_text()); rows=d['mismatch_rows']; b=[r for r in rows if r['category']=='Q4_OK_ANNUAL_ERROR']; a=[r for r in rows if r['category']=='ANNUAL_OK_Q4_ERROR']
 cats=defaultdict(list)
 for r in b:
  if close(r['annual_db'],r['annual_thstrm']) and not close(r['annual_db'],r['annual_frmtrm']): k='db_annual_eq_thstrm'
  elif close(r['annual_db'],r['annual_frmtrm']) and not close(r['q4_db'],r['q4_policy']): k='db_annual_eq_frmtrm'
  elif not close(r['annual_db'],r['annual_thstrm']) and not close(r['annual_db'],r['annual_frmtrm']): k='db_annual_other'
  else: k='other'
  cats[k].append(r)
 def dist(xs):
  return {'count':len(xs),'by_year':dict(sorted(Counter(str(x['year']) for x in xs).items())),
          'by_kpi_status':dict(Counter(x.get('kpi_status') or 'NULL' for x in xs)),
          'fnguide_present':sum(x.get('fnguide_value') is not None for x in xs),
          'naver_present':sum(x.get('naver_value') is not None for x in xs),
          'sample_10':xs[:10]}
 out={'artifact':'ofs_q4_annual_breakdown_20261107','read_only':True,'db_writes':0,'source':str(SRC),
      'assertions':{'b_input':len(b),'b_partition':sum(len(v) for v in cats.values()),'a_input':len(a)},
      'b_total':len(b),'b_partitions':{k:dist(v) for k,v in sorted(cats.items())},
      'a_q4_error':dist(a),
      'policy_check':{'2023_plus_annual':'next-year frmtrm convention was used by the audit, but OFS FnGuide agreement must be checked before applying it wholesale','2016_2022':'next-year restated comparison was used; overlap with the 2023+ convention is not assumed','db_annual_eq_thstrm_confirmed_kpi':sum(1 for r in cats['db_annual_eq_thstrm'] if r.get('kpi_status') in ('확정','확정(2소스)'))},
      'conclusion':{'policy_judgement_groups':len(cats['db_annual_eq_thstrm'])+len(cats['db_annual_eq_frmtrm']), 'obvious_data_error_groups':len(cats['db_annual_other'])+len(cats['a_q4_error']) if 'a_q4_error' in cats else len(cats['db_annual_other'])+len(a)},
      'approval_requested':False}
 assert out['assertions']['b_input']==2525 and out['assertions']['b_partition']==2525 and out['assertions']['a_input']==66
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2,default=str)+'\n')
 print(json.dumps({'output':str(OUT),'b_total':len(b),'partitions':{k:len(v) for k,v in cats.items()},'a':len(a),'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
