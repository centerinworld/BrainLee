#!/usr/bin/env python3
import hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
src = json.loads((ROOT / 'research_outputs/sessionB_capex_rid_candidates_20261107.json').read_text())
rid = [x for x in src['candidates'] if not (x['stock_code']=='049550' and x['year']==2024 and x['quarter']==0 and x['report_type']=='CFS')]
assert len(rid) == 9
for x in rid:
    assert x['after'] >= 0
    assert abs(x['after']-x['fnguide_value']) <= 2_000_000
    assert x['before'] is None or abs(x['after']-x['fnguide_value']) < abs(x['before']-x['fnguide_value'])
rid_payload = {'read_only': True, 'db_writes': 0, 'summary': {'candidate_hash': '', 'candidate_count': len(rid)}, 'candidates': rid, 'candidate_count': len(rid), 'source_candidate_hash': src['candidate_hash']}
rid_hash = hashlib.sha256(json.dumps(rid, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
rid_payload['candidate_hash'] = rid_hash
rid_payload['summary']['candidate_hash'] = rid_hash
(ROOT/'research_outputs/sessionB_capex_rid_candidates_v2_20261108.json').write_text(json.dumps(rid_payload, ensure_ascii=False, indent=2)+'\n')

all_rc = json.loads((ROOT/'research_outputs/sessionB_capex_rcapint_20261107.json').read_text())['rows']
rc = [x for x in all_rc if x['classification']=='a_unconfirmed_to_confirmed']
assert len(rc) == 3
rc_rows=[]
rc_ids={('059090',2025,0):666172,('059090',2026,1):150938,('059090',2024,0):666171}
rc_rcepts={('059090',2025,0):'20260323001611',('059090',2026,1):'20260515003117',('059090',2024,0):'20250321001867'}
for x in rc:
    k=(x['key'][0],x['key'][1],x['key'][2])
    row = {'table':'cash_flow_data','row_id':rc_ids[k],'stock_code':x['key'][0],'year':x['key'][1],'quarter':x['key'][2], 'report_type':x['key'][3], 'field':'capex_q' if x['compared_column']=='capex_q' else 'capex', 'op':'UPDATE','before':x['db_value'],'after':x['new'],'fnguide_value':x['fnguide_value'],'source':'dart_capex_ppe_rcapint','raw_path':x['path'],'rcept_no':rc_rcepts[k],'account_evidence': [{'account_id':x['old_account_id'],'account_nm':x['old_account_nm'],'amount':x['old']},{'account_id':'ifrs-full_BorrowingCostsCapitalised','account_nm':'자본화차입원가에 의한 유형자산의 취득','amount':x['addon']}], 'formula':'유형자산의 취득 + 자본화차입원가에 의한 유형자산의 취득','period_rule':'Q1 direct' if x['key'][2]==1 else 'annual direct','as_of':'2026-11-08'}
    assert row['after'] >= 0 and abs(row['after']-row['fnguide_value']) <= 2_000_000
    rc_rows.append(row)
rc_hash=hashlib.sha256(json.dumps(rc_rows,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
(ROOT/'research_outputs/sessionB_capex_capint_candidates_v1_20261108.json').write_text(json.dumps({'read_only':True,'db_writes':0,'summary':{'candidate_hash':rc_hash,'candidate_count':3},'candidates':rc_rows,'candidate_count':3,'candidate_hash':rc_hash},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'rid_count':9,'rid_hash':rid_hash,'rcapint_count':3,'rcapint_hash':rc_hash},ensure_ascii=False))
