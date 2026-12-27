#!/usr/bin/env python3
"""Prepare/apply complete ledger duplicate cleanup; dry-run is default."""
import argparse, json, sys, re, hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]; sys.path.insert(0,str(ROOT))
from db_compat import connect_primary_db

PLAN=ROOT/"research_outputs/ledger_duplicate_audit_business_key_20261107.json"
APPROVAL="agent_consensus_ledger_duplicate_cleanup_20261107"

def group_is_complete_duplicate(group):
    return group.get('category') == 'a_complete_duplicate'

def choose_group_action(group, protected_ids):
    if not group_is_complete_duplicate(group): return {'action':'exclude','delete_ids':[]}
    ids=[group['keep_id']]+group['delete_ids']; refs=[i for i in ids if i in set(protected_ids)]
    if len(refs)>1: return {'action':'report_only','delete_ids':[],'protected_ids':refs}
    keep=refs[0] if refs else group['keep_id']
    return {'action':'delete_candidates','keep_id':keep,'delete_ids':[i for i in ids if i!=keep],'protected_ids':refs}

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--apply',action='store_true'); ap.add_argument('--approval-ref'); args=ap.parse_args()
    if args.apply and args.approval_ref != APPROVAL: raise SystemExit('approval-ref mismatch')
    plan=json.loads(PLAN.read_text())
    result={'read_only':not args.apply,'db_writes':0,'plan':str(PLAN),'apply':args.apply,'approval_ref':args.approval_ref,'protected_scope_rule':'if data_fix_log scope contains <table>/<id>/<field> or id=<id>, keep referenced row and delete another row','groups':{}}
    conn=connect_primary_db(readonly=not args.apply)
    scope_rows=conn.execute("SELECT table_name, scope FROM data_fix_log").fetchall()
    protected_by_table={'financial_data':set(),'cash_flow_data':set()}
    for table,scope in scope_rows:
        text=str(scope or '')
        for m in re.finditer(r'(?:^|[/\s])id[=/](\d+)|(?:^|[/\s])(?:financial_data|cash_flow_data)/(\d+)', text):
            rid=int(m.group(1) or m.group(2)); target=table if table in protected_by_table else ('financial_data' if 'financial_data' in text else 'cash_flow_data' if 'cash_flow_data' in text else None)
            if target: protected_by_table[target].add(rid)
    for table in ('financial_data','cash_flow_data'):
        groups=plan['tables'][table]['groups']; protected=[]; deletions=[]; report_only=[]
        for g in groups:
            if g['category'] != 'a_complete_duplicate': continue
            ids=[g['keep_id']]+g['delete_ids']; refs=[i for i in ids if i in protected_by_table[table]]
            if len(refs)>1: report_only.append({'key':g['key'],'ids':ids,'protected_ids':refs}); continue
            keep=refs[0] if refs else g['keep_id']; protected.extend(refs); deletions.extend(i for i in ids if i!=keep)
        result['groups'][table]={'complete_duplicate_groups':sum(g['category']=='a_complete_duplicate' for g in groups),'delete_ids':deletions,'protected_ids':protected,'report_only_groups':report_only,'planned_backup_table':f'{table}_backup_ledger_dedup_20261107','readback_assert':'remaining key count exactly 1 and remaining values equal deleted values'}
    result['candidate_hash']=hashlib.sha256(json.dumps(result['groups'],sort_keys=True,default=str).encode()).hexdigest()
    print(json.dumps(result,ensure_ascii=False,indent=2))
if __name__=='__main__': main()
