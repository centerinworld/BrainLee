#!/usr/bin/env python3
"""C-23: enrich the frozen v6 D&A candidate evidence; never touch the DB."""
import copy, hashlib, json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
INPUT=ROOT/'research_outputs/sessionC_da_fnguide_v6_20261104.json'
OUTPUT=ROOT/'research_outputs/sessionC_da_fnguide_v7_20261104.json'

def candidate_hash(rows):
    material='\n'.join(sorted(f"{x['row_id']}|{x['column']}|{x['before']}|{x['after']}" for x in rows))
    return hashlib.sha256(material.encode()).hexdigest()

def main():
    v6=json.loads(INPUT.read_text(encoding='utf-8'))
    frozen=copy.deepcopy(v6.get('candidates', []))
    old_hash=candidate_hash(frozen)
    expected=v6.get('candidate_hash')
    if old_hash != expected:
        raise SystemExit(f'CANDIDATE_HASH_INPUT_MISMATCH expected={expected} actual={old_hash}')
    enriched=[]
    for row in frozen:
        x=copy.deepcopy(row)
        x['op']='null_fill' if x.get('before') is None else 'value_fill'
        x['source']='fnguide_direct'
        x['as_of']=x.get('fetched_at')
        x['field']=x['column']
        enriched.append(x)
    new_hash=candidate_hash(enriched)
    if new_hash != old_hash:
        raise SystemExit(f'CANDIDATE_HASH_CHANGED old={old_hash} new={new_hash}')
    null_sample=[]
    for x in enriched:
        if x.get('op')=='null_fill' and len(null_sample)<30:
            null_sample.append({'row_id':x['row_id'],'column':x['field'],'before':None,'after':x['after'],'snapshot_key':x.get('snapshot_key')})
    out=copy.deepcopy(v6)
    out['approval_ref']='da_fnguide_20261104_v7'
    out['candidates']=enriched
    out['candidate_hash']=old_hash
    out['candidate_hash_short']=old_hash[:12]
    out['null_before_sample']=null_sample
    out['counts']={**out.get('counts',{}),'null_before':sum(x['op']=='null_fill' for x in enriched),'value_before':sum(x['op']=='value_fill' for x in enriched),'candidate_rows':len(enriched)}
    out['evidence_reinforcement']={'candidate_set_unchanged':True,'candidate_hash_unchanged':True,'db_writes':0,'source':'fnguide_direct','as_of_source':'candidate.fetched_at / financial_source_snapshot.fetched_at'}
    OUTPUT.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'output':str(OUTPUT),'rows':len(enriched),'null_before':out['counts']['null_before'],'value_before':out['counts']['value_before'],'candidate_hash':old_hash[:12],'db_writes':0},ensure_ascii=False))

if __name__=='__main__': main()
