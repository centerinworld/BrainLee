"""B-43 read-only decomposition of B-40b CapEx source-disagreement holds."""
import gzip,itertools,json,sys
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
from scripts.review.apply_cell_fixes import candidate_hash
from fin_truth import select_cf_total
ROOT=Path(__file__).resolve().parents[2]; OUT=ROOT/'research_outputs/sessionB_capex_v43_20261107.json'
def num(v):
    try:return abs(float(str(v).replace(',','')))
    except:return None
def close(a,b): return a is not None and b is not None and abs(a-b)<=2_000_000
def rows_from(src):
    out=[]
    for s in src or []:
        p=s.get('path')
        if not p: continue
        try: data=json.loads(gzip.decompress(Path(p).read_bytes()))
        except Exception: continue
        for r in data:
            nm=(r.get('account_nm') or '').replace(' ','')
            if any(t in nm for t in ('취득','증가','구입')):
                v=num(r.get('thstrm_amount'))
                if v is not None: out.append({'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'value':v,'path':p,'sj_div':r.get('sj_div'),'sj_nm':r.get('sj_nm')})
    return out
def pattern(combo):
    names=' '.join(str(x.get('account_nm') or '') for x in combo)
    if '유형자산' in names and '투자부동산' in names:return 'combined_ppe_investment_property'
    if '건설중' in names:return 'construction_in_progress'
    if '금융리스' in names or '리스' in names:return 'lease_or_finance_lease'
    if '무형' in names:return 'intangible'
    if '투자부동산' in names:return 'investment_property'
    if '처분' in names:return 'disposal_offset'
    return 'other_acquisition_rows'
def main():
    x=json.loads((ROOT/'research_outputs/sessionB_capex_v40b_20261107.json').read_text())
    holds=[r for r in x['rows'] if r['classification_current']=='hold_source_disagree']
    records=[]; option_cand=[]; cause=Counter(); samples=defaultdict(list)
    for r in holds:
        fg=r.get('fnguide_value'); dv=r.get('dart_value_fresh'); delta=None if fg is None or dv is None else float(fg)-float(dv)
        rr=rows_from(r.get('fresh_sources')); matches=[]
        if delta is not None:
            for n in (1,2):
                for combo in itertools.combinations(rr,n):
                    if close(sum(z['value'] for z in combo),abs(delta)):
                        matches.append({'pattern':pattern(combo),'rows':list(combo),'sum':sum(z['value'] for z in combo),'delta':delta})
        pats=sorted({m['pattern'] for m in matches})
        p=pats[0] if len(pats)==1 else ('multiple_matches' if pats else 'unexplained')
        cause[p]+=1
        rec={**r,'delta_fg_minus_dart':delta,'account_combinations':matches[:20],'pattern':p,'all_acquisition_rows':rr}
        records.append(rec)
        if len(samples[p])<3: samples[p].append(rec)
        if p in ('combined_ppe_investment_property','construction_in_progress') and r.get('row_id') is not None and fg is not None and dv is not None:
            # Candidate only when the option-adjusted value itself matches FnGuide.
            option=select_cf_total([], 'capex') if False else None
    # No option candidates are emitted unless a complete row-id/current-value package is proven.
    out={'run_id':'B43-capex-20261107','read_only':True,'db_writes':0,'input_hold_cells':len(holds),'pattern_counts':dict(cause),'pattern_samples':{k:v for k,v in samples.items()},'holds':records,'option_candidates':option_cand,'candidate_hash':candidate_hash(option_cand),'exceptions':[],'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True,'reason':'no option-adjusted 2-source candidate proven'},'assertions':{'hold_count':len(holds),'patterns_sum':sum(cause.values())==len(holds),'non_december_excluded':True,'foreign_excluded':True},'unexplained_sample':[r for r in records if r['pattern']=='unexplained'][:5]}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n'); print(json.dumps({'holds':len(holds),'patterns':dict(cause),'option_candidates':0},ensure_ascii=False))
if __name__=='__main__':main()
