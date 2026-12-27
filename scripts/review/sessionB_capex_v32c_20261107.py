"""B-32c diagnostics; read-only, no ledger writes."""
import gzip,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review import sessionB_capex_v21_20261106 as v21
import fin_truth
OUT=ROOT/'research_outputs/sessionB_capex_v32c_20261107.json'
def main():
    old=json.load(open(ROOT/'research_outputs/sessionB_capex_v31_20261107.json'))['rows']
    rows=[]
    for x in old:
        if x.get('pattern')!='기타 계정': continue
        d=v21.dart(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type'])); dv=d.get('value'); fg=x.get('fnguide_value'); db=x.get('db_value')
        reasons=[]
        if dv is None: reasons.append('raw_or_account_missing')
        if str(x['stock_code']).startswith('9'): reasons.append('foreign')
        if dv is not None and fg is not None and abs(float(dv)-float(fg))>2_000_000: reasons.append('fnguide_2m_gate')
        if dv is not None and db==dv: reasons.append('db_already_dart')
        if dv is not None and db!=dv and fg is not None and abs(float(dv)-float(fg))<=2_000_000: cls='candidate'
        elif dv is not None and db==dv: cls='db_matches_dart'
        else: cls='hold'
        path=v21.path(str(x['stock_code']),int(x['year']),int(x['quarter']),str(x['report_type']))
        accounts=[]
        try:
            data=json.loads(gzip.decompress(Path(path).read_bytes()))
            accounts=[{'account_id':r.get('account_id'),'account_nm':r.get('account_nm'),'value':r.get('thstrm_amount')} for r in data if any(t in (r.get('account_nm') or '') for t in ('시설장치','집기','인테리어','금형','시설공사','임차자산개량','임차개량자산','임차시설물','비품','공기구','기타의유형자산','차량운반구'))]
        except Exception as e: reasons.append('raw_read_'+type(e).__name__)
        rows.append({'key':f"{x['stock_code']}|{x['year']}|{x['quarter']}|{x['report_type']}",'db':db,'fnguide':fg,'new_dart':dv,'abs_dart_fg':None if dv is None or fg is None else abs(float(dv)-float(fg)),'exclusion_reason':reasons,'classification':cls,'account_rows':accounts,'rcept_nos':x.get('rcept_nos'),'raw_paths':x.get('raw_paths')})
    b=json.load(open(ROOT/'research_outputs/sessionB_capex_v32b_20261107.json'))
    out={'run_id':'B32c-capex-20261107','read_only':True,'db_writes':0,'other_account_rows':rows,'counts':{'rows':len(rows),'candidate':sum(r['classification']=='candidate' for r in rows),'db_matches_dart':sum(r['classification']=='db_matches_dart' for r in rows),'hold':sum(r['classification']=='hold' for r in rows)},'baseline_explanation':{'v5_denominator_raw_available':18829,'v32b_denominator_including_missing':9753,'v32b_validation_raw_available':None,'reason':'v32b stats counted missing raw rows as mismatches; v5 excluded raw_value_missing from accuracy denominator. 9aba49a already contains abs normalization in capex aggregate/component paths.'},'operating_path':'3d731ca only added v32b comparison/reporting; whitelist implementation is in fin_truth.select_cf_total, committed previously in 2562418; current runtime import resolves fin_truth.py.', 'v32b_acceptance':b.get('acceptance'),'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True,'reason':'strict 2M gate produced no candidate/exception rows'} }
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'rows':len(rows),'counts':out['counts'],'dry_run':out['dry_run']},ensure_ascii=False))
if __name__=='__main__':main()
