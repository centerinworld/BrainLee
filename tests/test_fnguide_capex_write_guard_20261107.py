import inspect
from collectors import fnguide_financial_collector as collector

def test_fnguide_capex_is_not_written_even_when_override():
    assert collector._fnguide_allowed_cashflow_updates({'capex':10,'capex_q':5}) == {}

def test_fnguide_depreciation_remains_writable():
    assert collector._fnguide_allowed_cashflow_updates({'depreciation':10,'depreciation_q':5}) == {'depreciation':10,'depreciation_q':5}

def test_fnguide_capex_null_fill_is_blocked_but_da_is_kept():
    assert collector._fnguide_allowed_cashflow_updates({'capex':10,'depreciation':20}) == {'depreciation':20}

def test_new_row_insert_filters_capex_but_keeps_existing_cf_and_da():
    data = collector._fnguide_insert_cashflow_data({'capex':10,'capex_q':5,'operating_cf':7,'depreciation':20})
    assert 'capex' not in data and 'capex_q' not in data
    assert data['operating_cf'] == 7 and data['depreciation'] == 20

def test_collector_parent_path_does_not_generate_fnguide_q_cashflow_values():
    source = inspect.getsource(collector.fetch_fnguide_all)
    for field in ('operating_cf_q','investing_cf_q','financing_cf_q','capex_q'):
        assert field not in source
