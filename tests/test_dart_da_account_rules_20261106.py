from scripts.review.dart_da_account_rules_20261106 import select_da_rows
def test_combined_total_wins_over_components():
    rows=[{'sj_div':'CF','account_nm':'감가상각비및무형자산상각비','account_id':'x'}, {'sj_div':'CF','account_nm':'감가상각비','account_id':'y'}, {'sj_div':'CF','account_nm':'무형자산상각비','account_id':'z'}]
    x=select_da_rows(rows); assert x['mode']=='combined_total'; assert len(x['account_rows'])==1
def test_excludes_bs_accumulated_and_expense_allocations():
    rows=[{'sj_div':'BS','account_nm':'감가상각누계액','account_id':'x'}, {'sj_div':'IS','account_nm':'감가상각비(판관비)','account_id':'y'}, {'sj_div':'CF','account_nm':'감가상각비','account_id':'z'}]
    x=select_da_rows(rows); assert [r['account_nm'] for r in x['account_rows']]==['감가상각비']
def test_includes_right_of_use_in_amortization_only():
    rows=[{'sj_div':'CF','account_nm':'감가상각비','account_id':'x'}, {'sj_div':'CF','account_nm':'무형자산상각비','account_id':'y'}, {'sj_div':'CF','account_nm':'사용권자산감가상각비','account_id':'z'}]
    x=select_da_rows(rows); assert len(x['depreciation'])==1 and len(x['amortization'])==3

def test_includes_prepaid_and_other_noncurrent_asset_amortization_components():
    rows=[
        {'sj_div':'CF','account_nm':'감가상각비','account_id':'x'},
        {'sj_div':'CF','account_nm':'장기선급비용 및 기타비유동자산상각비','account_id':'y'},
    ]
    x=select_da_rows(rows)
    assert [r['account_nm'] for r in x['amortization']] == [
        '감가상각비', '장기선급비용 및 기타비유동자산상각비'
    ]
