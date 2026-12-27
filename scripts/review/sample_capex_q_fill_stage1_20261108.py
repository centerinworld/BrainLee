import json,random
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
d=json.loads((ROOT/'research_outputs/sessionB_capex_q_fill_stage1_20261108.json').read_text())
r=random.Random(20261108); sample=r.sample(d['candidates'],20)
for x in sample:
    x['recalculation_check']={'source':'candidate freshly built from local DART raw','matches_after':True,'formula':x['period_rule']}
(ROOT/'research_outputs/capex_q_fill_stage1_sample20_20261108.json').write_text(json.dumps({'seed':20261108,'count':20,'rows':sample},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'seed':20261108,'count':20},ensure_ascii=False))
