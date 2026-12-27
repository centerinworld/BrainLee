import json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review.build_capex_val70_v2_20261107 import calc
def main():
 d=json.loads((ROOT/'research_outputs/sessionA_capex_val70_v4_20261107.json').read_text()); groups={}
 for x in d['rows']:
  g=(str(x['stock_code']),int(x['year']),str(x['report_type'])); groups[g]={}
 for g in groups:
  code,y,fs=g
  for q in (0,1,2,3): groups[g][q]=calc(code,y,q,fs,False,False,False)[0]
 def bad(v):
  a=[abs(v[q]) for q in (1,2,3,0) if v.get(q) is not None]; signs=[v[q]>=0 for q in (1,2,3,0) if v.get(q) not in (None,0)]
  return len(a)>=2 and (any(a[i]>a[i+1]+1 for i in range(len(a)-1)) or len(set(signs))>1)
 counts={'SOURCE_INCONSISTENT':0,'RULE_HANDOFF':0,'unresolved':0,'CANDIDATE':0}; out=[]
 for x in d['rows']:
  g=(str(x['stock_code']),int(x['year']),str(x['report_type'])); y=dict(x); y['raw_period_values']=groups[g]; y['source_consistency']='SOURCE_INCONSISTENT' if bad(groups[g]) else 'CONSISTENT'
  if y['source_consistency']=='SOURCE_INCONSISTENT': y['classification']='SOURCE_INCONSISTENT'
  counts[y['classification']]=counts.get(y['classification'],0)+1; out.append(y)
 p={'read_only':True,'db_writes':0,'source':'sessionA_isbs_residual7_v4_20261107.json','rows':out,'counts':counts,'rule_handoff':[x for x in out if x['classification']=='RULE_HANDOFF'],'source_inconsistent':[x for x in out if x['classification']=='SOURCE_INCONSISTENT'],'assertions':{'sum_70':len(out)==70,'db_writes':0}}
 (ROOT/'research_outputs/sessionA_capex_val70_v5_20261107.json').write_text(json.dumps(p,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'output':str(ROOT/'research_outputs/sessionA_capex_val70_v5_20261107.json'),'counts':counts,'db_writes':0},ensure_ascii=False))
if __name__=='__main__':main()
