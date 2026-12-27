import importlib.util
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('v7',ROOT/'scripts/review/apply_da_fnguide_direct_v7_20261030.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class C:
    def execute(self,sql,params):
        class R:
            def fetchone(self): return (1,)
        return R()
def test_q4_only_group_is_held():
    x={'id':1,'table':'cash_flow_data','stock_code':'1','year':2025,'quarter':4,'report_type':'CFS','field':'depreciation_q','current_value':1,'correction_value':2,'row_kind':'derived_q4_q','q3_cumulative':1,'group_key':'g'}
    _,h,ch=m.plan(C(),[x]); assert h['NO_ANNUAL_ROW_IN_GROUP']==1 and not ch
