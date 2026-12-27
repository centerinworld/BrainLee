"""B-48 FX 59-cell reclassification, read-only."""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from db_compat import connect_primary_db
ROOT=Path(__file__).resolve().parents[2]
def main():
    x=json.loads((ROOT/'research_outputs/sessionB_capex441_v2_20261107.json').read_text())['fx_basis_59']['rows']
    c=connect_primary_db(readonly=True,timeout=900);out=[];counts={'null_fill_candidate':0,'row_missing':0,'calc_disagree':0}
    for r in x:
        k=r['key'];z=c.execute('select id,capex,capex_q from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s',(k[0],k[1],k[2],k[3])).fetchone();db=None if not z else (z[2] if k[4]=='capex_q' else z[1]);fg=r.get('fnguide_value'); cls='row_missing' if not z else ('null_fill_candidate' if db is None and r.get('dart_value') is not None and fg is not None and abs(float(r['dart_value'])-float(fg))<=max(2000000,abs(float(fg))*.005) else 'calc_disagree');counts[cls]+=1;out.append({'key':k,'ledger_row':None if not z else {'id':z[0],'capex':z[1],'capex_q':z[2]},'db_value':db,'fnguide_value':fg,'raw_policy_value':r.get('dart_value'),'classification':cls,'fx_independent_check':'Session-A FX table required; no DB/original ratio used'})
    c.close();payload={'run_id':'B48-capex-fx59-20261107','read_only':True,'db_writes':0,'input':len(x),'counts':counts,'rows':out,'r_cip_dependency':'none; existing selector only','dry_run':{'planned_cells':counts['null_fill_candidate'],'db_writes':0,'rollback':True}}
    (ROOT/'research_outputs/sessionB_capex_fx59_20261107.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
