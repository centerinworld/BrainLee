import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
src=json.loads((ROOT/'research_outputs/sessionB_capex_q_null_writer_dryrun_20261108.json').read_text())
rows=[x for x in src['plan'] if x.get('fnguide_value') is not None]
groups={}
for x in rows: groups.setdefault((x['stock_code'],x['year'],x['quarter'],x['report_type'],'capex_q'),[]).append(x)
for key,items in groups.items():
    for x in items: x['duplicate_group']=list(key) if len(items)>1 else None; x['duplicate_group_rows']=len(items)
assert all(x.get('rcept_nos') and x.get('raw_paths') and x.get('account_evidence') is not None for x in rows)
for x in rows:
    assert x['before'] is None and x['after']>=0 and x.get('rcept_no')
h=hashlib.sha256(json.dumps(rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
out={'read_only':True,'db_writes':0,'summary':{'candidate_hash':h,'candidate_count':len(rows),'unique_key_count':len(groups),'row_count':len(rows)},'candidates':rows,'candidate_hash':h,'candidate_count':len(rows),'unique_key_count':len(groups),'source':'sessionB_capex_q_null_writer_dryrun_20261108.json'}
(ROOT/'research_outputs/sessionB_capex_q_fill_stage1_20261108.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'candidate_count':len(rows),'candidate_hash':h},ensure_ascii=False))
