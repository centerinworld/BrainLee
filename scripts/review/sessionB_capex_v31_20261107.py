"""B-31 read-only decomposition of CapEx component-sum residuals."""
import gzip,itertools,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
import fin_truth
INP=ROOT/'research_outputs/sessionB_capex_v30_20261107.json'; OUT=ROOT/'research_outputs/sessionB_capex_v31_20261107.json'
def val(v):
 try:return abs(float(str(v).replace(',','')))
 except:return None
def label(n):
 n=(n or '').replace(' ','')
 if '무형' in n:return '무형 포함'
 if '투자부동산' in n:return '투자부동산 포함'
 if '사용권' in n or '리스' in n:return '사용권 포함'
 if '처분' in n or '매각' in n:return '매각(처분) 상계'
 if '건설중' in n:return '건설중 제외'
 return '기타 계정'
def main():
 d=json.load(open(INP)); rows=d['extraction_issue_144']['samples']
 # v30 retains samples only; recover the full 144 from v29 source.
 v29=json.load(open(ROOT/'research_outputs/sessionB_capex_v29_20261107.json'))
 rows=[r for r in v29['source_disagree']['rows'] if r.get('cause')=='extraction_issue']
 findings=[]; counts=Counter()
 for r in rows:
  path=(r.get('raw_paths') or [None])[0]; raw=[]
  if path and Path(path).exists():
   try: raw=json.loads(gzip.decompress(Path(path).read_bytes()))
   except Exception: raw=[]
  hit=fin_truth.select_cf_total(raw,'capex') if raw else None
  base=sum(val(x.get('thstrm_amount')) or 0 for x in (hit or {}).get('component_rows',[]))
  delta=float(r['fnguide_value'])-base if r.get('fnguide_value') is not None else None
  eligible=[]
  for x in raw:
   nm=x.get('account_nm') or ''; aid=x.get('account_id')
   if ('취득' in nm or '증가' in nm) and x.get('sj_div') in (None,'CF'):
    vv=val(x.get('thstrm_amount'))
    if vv is not None: eligible.append({'account_id':aid,'account_nm':nm,'value':vv,'pattern':label(nm)})
  matches=[]
  if delta is not None:
   for k in (1,2):
    for combo in itertools.combinations(eligible,k):
     if abs(sum(x['value'] for x in combo)-delta)<=2_000_000: matches.append(list(combo))
  pats=[]
  for combo in matches:
   pats.append('+'.join(sorted(set(x['pattern'] for x in combo))))
  cause=pats[0] if pats else '설명 불가'
  counts[cause]+=1
  findings.append({**r,'dart_component_sum':base,'delta_fg_minus_dart':delta,'investment_rows':eligible,'matching_combinations':matches[:10],'pattern':cause})
 samples={k:[x for x in findings if x['pattern']==k][:3] for k in counts}
 payload={'run_id':'B31-capex-20261107','read_only':True,'db_writes':0,'input_count':len(findings),'pattern_counts':dict(counts),'pattern_samples':samples,'rows':findings,'validation_effect':{'gold_set_count':19230,'baseline_normalized_validation_pct':98.631,'new_rule_adopted':False,'reason':'decomposition only; no rule was applied to the extractor'},'approval_candidates':[],'note':'DART capex_ppe remains the policy source; FnGuide is confirmation only.'}
 OUT.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'rows':len(findings),'patterns':dict(counts)},ensure_ascii=False))
if __name__=='__main__':main()
