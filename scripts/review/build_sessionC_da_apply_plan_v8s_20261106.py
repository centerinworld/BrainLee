#!/usr/bin/env python3
"""Read-only C-26a plan: remove protected v8 rows and document apply contract."""
import hashlib,json,sys
from collections import Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

V8=ROOT/'research_outputs/sessionC_da_fnguide_v8_20261106.json'
OUT=ROOT/'research_outputs/sessionC_da_apply_plan_v8s_20261106.json'
EXPECTED_PREFIX='2ae1dc40d96f03bf'

def h(rows):
    return hashlib.sha256('\n'.join(sorted(f"{x['row_id']}|{x['field']}|{x['before']}|{x['after']}" for x in rows)).encode()).hexdigest()

def main():
    v=json.loads(V8.read_text(encoding='utf-8')); c=connect_primary_db(readonly=True,timeout=900)
    subset=[]; excluded=[]
    for x in v['candidates']:
        table='cash_flow_data' if x['field']=='depreciation_q' else 'financial_data'
        r=c.execute(f'SELECT data_source FROM {table} WHERE id=%s',(x['row_id'],)).fetchone(); source=r[0] if r else None
        protected_reason=None
        s=str(source or '').lower()
        if 'restated_q_frmtrm' in s: protected_reason='restated_q_frmtrm'
        elif 'q2_fix84_20261030' in s: protected_reason='q2_fix84_20261030'
        if protected_reason:
            excluded.append({'row_id':x['row_id'],'table':table,'field':x['field'],'before':x['before'],'after':x['after'],'data_source':source,'protected_reason':protected_reason,'evidence_query':f"SELECT id,data_source,{x['field']} FROM {table} WHERE id={x['row_id']}"})
        else:
            subset.append({'row_id':x['row_id'],'table':table,'field':x['field'],'op':x['op'],'before':x['before'],'after':x['after'],'source':'fnguide_direct','as_of':x.get('as_of')})
    subset_hash=h(subset)
    if len(subset)!=328 or subset_hash[:16]!=EXPECTED_PREFIX: raise SystemExit(f'SUBSET_ASSERT_FAIL rows={len(subset)} hash={subset_hash}')
    split=Counter((x['table'],x['field']) for x in subset)
    if split[('cash_flow_data','depreciation_q')]!=100 or split[('financial_data','depreciation_amortization')]!=228: raise SystemExit(f'TABLE_SPLIT_ASSERT_FAIL {dict(split)}')
    backups={'cash_flow_data':'cash_flow_data_backup_20261106_da_fnguide_v8s','financial_data':'financial_data_backup_20261106_da_fnguide_v8s'}
    out={'read_only':True,'db_writes':0,'source_v8':'research_outputs/sessionC_da_fnguide_v8_20261106.json','candidate_hash_v8':v['candidate_hash'],'subset_candidates':subset,'subset_hash':subset_hash,'subset_hash_prefix_assert':subset_hash[:16]==EXPECTED_PREFIX,'excluded_protected':excluded,'table_split':{'cash_flow_data_depreciation_q':100,'financial_data_depreciation_amortization':228},'backup_plan':{t:{'backup_table':b,'target_row_ids':sum(1 for x in subset if x['table']==t),'row_count_assert':'SELECT COUNT(*) from backup table equals target row_id count; distinct row_id count also equals target'} for t,b in backups.items()},'apply_plan':{'single_transaction':True,'guard':'current field equals before, NULL-safe','on_any_drift':'rollback entire transaction and report drift rows','updates':328,'readback':328,'data_fix_log':328,'approval_ref':'agent_consensus_20261106_da_fnguide_20261106_v8s'},'kpi_before':{'unresolved':6121,'resolution_rate':39.4566,'run_id':'field_verif_20261106_062941'},'approval_line':'APPROVAL_REQUIRED: D&A 328칸 FnGuide 직접값 기입(v8 336칸 중 보호 8칸 제외, subset_hash 2ae1dc40d96f, cash_flow_data 100·financial_data 228, 두 테이블 백업·readback, 산출물 sessionC_da_apply_plan_v8s_20261106.json) | ref=da_fnguide_20261106_v8s | tier=CONSENSUS'}
    OUT.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps({'output':str(OUT),'subset_rows':len(subset),'excluded':len(excluded),'subset_hash':subset_hash,'db_writes':0},ensure_ascii=False))
if __name__=='__main__': main()
