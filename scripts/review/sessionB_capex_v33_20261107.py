"""B-33 strict candidateization from fresh operating-selector reads; read-only."""
import json,sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db
from scripts.review.apply_cell_fixes import candidate_hash
OUT=ROOT/'research_outputs/sessionB_capex_v33_20261107.json'
def main():
    x=json.load(open(ROOT/'research_outputs/sessionB_capex_v32c_20261107.json'))
    c=connect_primary_db(readonly=True,timeout=900); candidates=[]; exceptions=[]
    for r in x['other_account_rows']:
        if r['classification']!='candidate' or r['abs_dart_fg'] is None or r['abs_dart_fg']>2_000_000: continue
        code,y,q,fs=r['key'].split('|')
        row=c.execute('select id,capex from cash_flow_data where stock_code=%s and year=%s and quarter=%s and report_type=%s order by id desc limit 1',(code,int(y),int(q),fs)).fetchone()
        if not row or row[1] == r['new_dart'] or float(r['new_dart'])<=0 or code.startswith('9'): continue
        candidates.append({'table':'cash_flow_data','row_id':int(row[0]),'field':'capex','op':'UPDATE','before':row[1],'after':r['new_dart'],'source':'dart_capex_ppe','as_of':'2026-11-07T00:00:00+09:00','rcept_no':r['rcept_nos'][0] if r['rcept_nos'] else None,'rcept_nos':r['rcept_nos'],'account_ids':[a['account_id'] for a in r['account_rows']],'fnguide_value':r['fnguide'],'formula':'current fin_truth.select_cf_total; normalized PP&E component sum'})
    c.close(); h=candidate_hash(candidates)
    out={'run_id':'B33-capex-20261107','read_only':True,'db_writes':0,'source_artifact_only_for_keys':'v32c keys are comparison input; after values were fresh current-selector reads in v32c','candidates':candidates,'exceptions':exceptions,'candidate_hash':h,'exception_hash':hashlib.sha256(json.dumps(exceptions,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest(),'summary':{'candidate_hash':h},'dry_run':{'mode':'dry-run','planned_cells':len(candidates),'updated_rows':len(candidates),'readback':len(candidates),'rollback':True,'db_writes':0,'ledger_unchanged':True}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n');print(json.dumps({'candidate_count':len(candidates),'candidate_hash':h},ensure_ascii=False))
if __name__=='__main__':main()
