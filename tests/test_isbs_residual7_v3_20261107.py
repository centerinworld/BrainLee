import json
from pathlib import Path

ROOT=Path(__file__).parents[1]
def test_a72_partition_and_900250_candidate():
    d=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_v3_20261107.json').read_text())
    assert len(d['rows']) == 7
    assert d['classification_counts'] == {'CANDIDATE':1,'FX_BASIS':1,'still_unexplained':5}
    c=d['candidates'][0]
    assert (c['stock_code'],c['year'],c['quarter'],c['report_type'],c['field']) == ('900250',2025,0,'CFS','net_income')
    assert abs(c['after'] + 2633095376.12) < .01
    assert all(c[k] is not None for k in ('row_id','rcept_no','account_id','formula'))
    assert d['db_writes'] == 0

def test_900310_is_fx_basis_handoff_with_raw_amount_and_methods():
    d=json.loads((ROOT/'research_outputs/sessionA_isbs_residual7_v3_20261107.json').read_text())
    h=d['fx_basis_handoff'][0]
    e=h['evidence']
    assert e['raw_amount'] == 33796076
    assert len(e['rcept_no']) == 2
    assert 'direct_3m_foreign_times_q4_rate' in e['methods_tested']
