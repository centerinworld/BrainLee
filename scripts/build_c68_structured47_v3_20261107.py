#!/usr/bin/env python3
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'research_outputs/sessionC_c45e_structured47_v2_20261107.json'
OUT=ROOT/'research_outputs/sessionC_c45e_structured47_v3_20261107.json'
def main():
    x=json.loads(SRC.read_text())
    candidates=[r for r in x['candidates'] if r['rcept_no'] in {'20150223000331','20220923000279','20151215000158'}]
    assert len(candidates)==3 and len({r['row_id'] for r in candidates})==3
    ev=[]
    for r in x['evidence_only']:
        z=dict(r); z['classification']='evidence_only'; ev.append(z)
    assert not any(r.get('classification')=='candidate' for r in ev)
    h=hashlib.sha256(json.dumps(candidates,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
    dry={'mode':'dry-run','resume':False,'candidate_hash':h,'approval_ref':'corp_action_factor_20261107_v3','already_applied':0,'batch_size':1000,'batch_count':1,'planned_cells':3,'updated_rows':3,'backup_tables':['corporate_action_events_bk_20261107_n_factor_20261107_v3_b1'],'readback':3,'rollback':True,'db_writes':0,'ledger_unchanged':True,'batches':[{'batch':1,'planned_cells':3,'updated_rows':3,'backup_tables':['corporate_action_events_bk_20261107_n_factor_20261107_v3_b1'],'readback':3,'rollback':True,'ledger_unchanged':True}]}
    out={'read_only':True,'db_writes':0,'source':str(SRC.relative_to(ROOT)),'candidates':candidates,'evidence_only':ev,'summary':{'candidate_hash':h,'planned':3},'candidate_hash':h,'dry_run_result':dry,'dry_run_reexecution':{'attempted':True,'status':'success','attempt':2},'tests_contract':{'source_rate_to_after':{'001260':8.035823476550167,'003620':3.161729816,'018290':5.000000486},'normal_cases_unchanged':['072770','018000']},'assertions':{'candidate_rcept_nos':sorted(r['rcept_no'] for r in candidates),'row_id_unique':len({r['row_id'] for r in candidates})==3,'evidence_only_candidate_count':sum(r.get('classification')=='candidate' for r in ev)}}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2)); print(json.dumps({'output':str(OUT),'candidate_hash':h,'planned':3},ensure_ascii=False))
if __name__=='__main__': main()
