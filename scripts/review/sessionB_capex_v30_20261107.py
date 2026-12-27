"""B-30 read-only CapEx correction: strict exclusion and extraction-pattern audit."""
import hashlib,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
INP=ROOT/'research_outputs/sessionB_capex_v29_20261107.json'; OUT=ROOT/'research_outputs/sessionB_capex_v30_20261107.json'
def pattern(ids):
 s=' '.join(map(str,ids or []))
 if 'component_sum:' in s:return 'component_sum'
 if 'PurchaseOfPropertyPlantAndEquipment' in s:return 'ppe_aggregate'
 if '-표준계정코드 미사용-' in s:return 'unmapped_label'
 return 'other_account'
def main():
 d=json.load(open(INP)); extraction=[]; kept=[]; excluded=Counter()
 for r in d.get('source_disagree',{}).get('rows',[]):
  x={**r,'account_pattern':pattern(r.get('account_ids'))}
  if r.get('cause')=='extraction_issue': extraction.append(x)
 for r in d.get('nondecember',{}).get('rows',[]): excluded['nondecember']+=1
 candidates=[]; exceptions=[]
 # v29 candidate/exception rows are intentionally rechecked with strict gates.
 for r in d.get('candidates',[]):
  if str(r.get('stock_code','')).startswith('9'): excluded['foreign_listing']+=1; continue
  if r.get('fiscal_month') not in (None,12): excluded['nondecember']+=1; continue
  if r.get('before')==r.get('after'): excluded['no_change']+=1; continue
  if r.get('after') is None or float(r['after'])<=0: excluded['nonpositive']+=1; continue
  candidates.append(r)
 for r in d.get('exceptions',[]):
  if str(r.get('stock_code','')).startswith('9'): excluded['foreign_listing']+=1; continue
  if r.get('fiscal_month') not in (None,12): excluded['nondecember']+=1; continue
  if abs(float(r.get('db_value') or 0)-float(r.get('dart_value') or 0))>2_000_000: excluded['exception_tolerance']+=1; continue
  exceptions.append(r)
 ch=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(); eh=hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
 out={'run_id':'B30-capex-20261107','read_only':True,'db_writes':0,'source':str(INP.relative_to(ROOT)),'strict_assertions':{'before_ne_after':all(x.get('before')!=x.get('after') for x in candidates),'foreign_zero':not any(str(x.get('stock_code','')).startswith('9') for x in candidates+exceptions),'nondecember_zero':not any(x.get('fiscal_month') not in (None,12) for x in candidates+exceptions),'after_positive':all(float(x['after'])>0 for x in candidates)},'excluded_counts':dict(excluded),'extraction_issue_144':{'count':len(extraction),'patterns':dict(Counter(x['account_pattern'] for x in extraction)),'samples':{k:[x for x in extraction if x['account_pattern']==k][:5] for k in set(x['account_pattern'] for x in extraction)},'rule_change':'none adopted; existing gold-set validation was not rerun under a new rule'},'validation_before_after':{'before':'B-27e normalized validation 98.6310%','after':'unchanged; no extractor rule adopted'},'candidates':candidates,'exceptions':exceptions,'summary':{'candidate_hash':ch,'candidate_count':len(candidates),'exception_hash':eh,'exception_count':len(exceptions)},'candidate_hash':ch,'exception_hash':eh,'all_recomputed_rows':extraction}
 OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'extraction':len(extraction),'patterns':dict(Counter(x['account_pattern'] for x in extraction)),'candidate':len(candidates),'exceptions':len(exceptions),'excluded':dict(excluded),'candidate_hash':ch,'exception_hash':eh},ensure_ascii=False))
if __name__=='__main__':main()
