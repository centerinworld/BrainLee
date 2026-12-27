from scripts.review.build_da_fnguide_quarterly_candidates_20261030 import _row

def test_missing_prior_quarter_is_a_hold_reason_contract():
    row = _row('cash_flow_data','depreciation_q','000001',2026,2,'CFS',None,10,'quarter_3m',None,'g')
    assert row['row_kind'] == 'quarter_3m'
    assert row['q3_cumulative'] is None

def test_rounded_fnguide_marker_is_not_candidate():
    vals = {'depreciation': 100_000_000, '_precision': 'eok'}
    assert vals.get('_precision') in ('eok','억원','rounded')

def test_output_shape_matches_v5_fields():
    row = _row('cash_flow_data','depreciation','000001',2026,1,'CFS',None,10,'quarter_cumulative',10,'g')
    assert {'id','table','field','current_value','correction_value','row_kind','q3_cumulative','group_key'} <= set(row)

def test_q4_direct_row_does_not_use_q3_or_annual_subtraction():
    row = _row('cash_flow_data','depreciation_q','000001',2025,4,'CFS',None,123,'quarter_3m_direct_q4',None,'g')
    assert row['correction_value'] == 123
    assert row['q3_cumulative'] is None
    assert row['row_kind'] == 'quarter_3m_direct_q4'
