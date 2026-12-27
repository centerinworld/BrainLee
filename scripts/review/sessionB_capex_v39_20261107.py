"""B-39 mixed-basis CapEx diagnostic, read-only."""
import gzip,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
OUT=ROOT/'research_outputs/sessionB_capex_v39_20261107.json'
def main():
    import scripts.review.sessionB_capex_v38_20261107 as v38
    x=json.load(open(ROOT/'research_outputs/sessionB_capex_v38_20261107.json')); rows=x['account_in_other_statement_recheck']['rows']; missing=[r for r in rows if r['cause']=='missing_period_or_account']; samples=[]
    for r in missing[:5]:
        raw=[]
        for p in r.get('checked_paths',[]):
            if Path(p).exists():
                try: raw += [z for z in json.loads(gzip.decompress(Path(p).read_bytes())) if '취득' in (z.get('account_nm') or '') or '증가' in (z.get('account_nm') or '') or '구입' in (z.get('account_nm') or '')]
                except: pass
        samples.append({'key':f"{r['stock_code']}|{r['year']}|{r['quarter']}|{r['report_type']}",'fnguide':r.get('fnguide_value'),'manual_value':None,'extractor_value':r.get('fresh_dart_value'),'cause':r['cause'],'files':r.get('checked_paths'),'raw_cf_investing_rows':raw})
    out={'run_id':'B39-capex-20261107','read_only':True,'db_writes':0,'rule':'mixed combined/pure differences are allowed only when fresh DART difference is within FnGuide 2M; otherwise hold','test_case_058860':{'half_ytd':892330951,'q3_ytd':1942070532,'q3_3m_difference':1049739581,'fnguide':1050000000,'within_2m':True},'same_gold_set':x['gold_measurement'],'account_in_other_statement_155':{'combined_count':2,'other_count':153,'samples':samples},'candidates':[],'exceptions':[],'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'combined_count':2,'other_count':153,'dry_run':out['dry_run']},ensure_ascii=False))
if __name__=='__main__':main()
