import importlib.util
from pathlib import Path
spec=importlib.util.spec_from_file_location('fix',Path(__file__).parents[1]/'scripts/review/fix_cogsfill1_shards.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def test_gate_and_q4_formula_helpers():
    assert m.gate({'revenue':5000000,'gross_profit':1000000},4000000) is None
    assert m.gate({'revenue':5000000,'gross_profit':1000000},0) == 'gross_profit residual'

def test_q4_standalone_subtracts_q3_cumulative_from_annual(tmp_path):
    annual=tmp_path/'2025_0_CFS.json.gz'; q3=tmp_path/'2025_3_CFS.json.gz'
    annual.touch(); q3.touch()
    old=m.load
    m.load=lambda path: ([{'sj_div':'IS','account_id':'dart_CostOfSales','thstrm_amount':'1000'}]
                         if path == annual else
                         [{'sj_div':'IS','account_id':'dart_CostOfSales','thstrm_add_amount':'700'}])
    try:
        after, reason=m.q4_standalone({('X',2025,0,'CFS'):annual, ('X',2025,3,'CFS'):q3}, 'X', 2025, 'CFS')
        assert after == 300.0 and reason is None
    finally:
        m.load=old

def test_process_recomputes_q4_standalone_from_raw(tmp_path):
    annual=tmp_path/'2025_0_CFS.json.gz'; q3=tmp_path/'2025_3_CFS.json.gz'
    annual.touch(); q3.touch()
    src={'row_id':'1','quarter':'4','stock_code':'X','year':'2025','is_annual':'False','report_type':'CFS'}
    db=[(1,'X',2025,4,False,'CFS',None,500.0,200.0)]
    old=m.load
    m.load=lambda path: ([{'sj_div':'IS','account_id':'dart_CostOfSales','thstrm_amount':'300'}]
                         if path == annual else
                         [{'sj_div':'IS','account_id':'dart_CostOfSales','thstrm_add_amount':'100'}])
    try:
        out,drops,groups=m.process([src],db,{('X',2025,0,'CFS'):annual, ('X',2025,3,'CFS'):q3})
        assert out[0]['after'] == 200.0
        assert not drops and groups[(4,False,'CFS')] == 1
    finally:
        m.load=old

def test_process_uses_pg_quarter_for_empty_input_quarter(tmp_path):
    src={'row_id':'1','quarter':'','stock_code':'X','year':'2025','is_annual':'False','report_type':'CFS'}
    db=[(1,'X',2025,2,False,'CFS',None,100.0,20.0)]
    class P:
        def __init__(self): self.parent=tmp_path; self.name='2025_2_CFS.json.gz'
        def __str__(self): return str(self.parent/self.name)
    old=m.load; m.load=lambda _: [{'sj_div':'IS','account_id':'dart_CostOfSales','thstrm_amount':'80'}]
    try:
        out,drops,groups=m.process([src],db,{('X',2025,2,'CFS'):P()})
        assert out[0]['quarter']==2 and out[0]['after']==80.0
    finally: m.load=old
