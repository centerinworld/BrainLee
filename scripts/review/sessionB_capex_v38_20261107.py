"""B-38 combined PP&E/investment-property CapEx rule audit."""
import json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from scripts.review import sessionB_capex_v21_20261106 as v21
OUT=ROOT/'research_outputs/sessionB_capex_v38_20261107.json'
def main():
    m=json.load(open(ROOT/'research_outputs/_b38_measure.json')); base=json.load(open(ROOT/'research_outputs/sessionB_capex_v36_20261107.json')); rows=[r for r in base['rows'] if r['failure_stage']=='account_in_other_statement']; diag=Counter(); reclass=[]
    for r in rows:
        d=v21.dart(str(r['stock_code']),int(r['year']),int(r['quarter']),str(r['report_type'])); dv=d.get('value'); fg=r.get('fnguide_value'); db=r.get('db_current');
        combined=False
        for p in r.get('checked_paths',[]):
            if Path(p).exists():
                try:
                    data=json.loads(__import__('gzip').decompress(Path(p).read_bytes()))
                    combined |= any('유형자산' in (z.get('account_nm') or '') and '투자부동산' in (z.get('account_nm') or '') and z.get('sj_div')=='CF' for z in data)
                except: pass
        cause='combined_ppe_investment_property' if combined else ('missing_period_or_account' if dv is None else 'other_sj_div')
        diag[cause]+=1; reclass.append({**r,'fresh_dart_value':dv,'fresh_fnguide_diff':None if dv is None or fg is None else abs(float(dv)-float(fg)),'cause':cause})
    out={'run_id':'B38-capex-20261107','read_only':True,'db_writes':0,'rule':'CF combined 유형자산 및 투자부동산 취득 accepted only when no pure PP&E rows; pure investment property remains excluded','combined_rule_tests':['combined line accepted','pure PP&E wins over combined line'],'gold_measurement':m,'account_in_other_statement_recheck':{'input':155,'cause_counts':dict(diag),'rows':reclass},'candidates':[],'exceptions':[],'dry_run':{'planned_cells':0,'db_writes':0,'rollback':True,'note':'no approval package emitted in this diagnostic output'}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'cause_counts':dict(diag),'new_validation':m['new_validation'],'regression':m['regression_count'],'improvement':m['improvement_count']},ensure_ascii=False))
if __name__=='__main__':main()
