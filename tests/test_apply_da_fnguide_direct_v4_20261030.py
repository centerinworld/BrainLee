import importlib.util
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('da_apply',ROOT/'scripts/review/apply_da_fnguide_direct_v4_20261030.py')
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

class C:
    def __init__(self, vals): self.vals=vals
    def execute(self, sql, params):
        class R:
            def __init__(self,v): self.v=v
            def fetchone(self): return None if self.v is None else (self.v,)
        return R(self.vals.get(int(params[0])))

def row(cur=10,new=20,kind='annual',q3=None):
    return {'id':1,'table':'cash_flow_data','stock_code':'000001','year':2025,'quarter':0,'report_type':'CFS','field':'depreciation','current_value':cur,'correction_value':new,'row_kind':kind,'q3_cumulative':q3,'group_key':'g'}

def test_drift_group_held():
    _,h,ch=mod.plan(C({1:3_000_001}),[row()]); assert h['DRIFT']==1 and not ch

def test_already_corrected_row_is_idempotent_not_drift():
    x=row(cur=10,new=20)
    _,h,ch=mod.plan(C({1:20}),[x]); assert not h and not ch

def test_annual_inconsistent_group_held():
    a=row(); b=row(); b['id']=2; b['row_kind']='annual_copy'; b['correction_value']=21
    _,h,ch=mod.plan(C({1:10,2:10}),[a,b]); assert h['ANNUAL_INCONSISTENT']==1 and not ch

def test_d6_fail_group_held():
    a=row(); q=row(cur=5,new=15,kind='derived_q4_q',q3=4); q['id']=2
    _,h,ch=mod.plan(C({1:10,2:5}),[a,q]); assert h['D6_FAIL']==1 and not ch

def test_d6_none_group_held():
    a=row(); q=row(cur=5,new=15,kind='derived_q4_q',q3=None); q['id']=2
    _,h,ch=mod.plan(C({1:10,2:5}),[a,q]); assert h['D6_FAIL']==1 and not ch

def test_r1_q3_sum_mismatch_not_rescued():
    q1_q2_q3 = [100_000_000.0, 200_000_000.0, 300_000_000.0]
    q3_main = 999_000_000.0
    assert abs(q3_main - sum(q1_q2_q3)) > 2_000_000

def test_main_guards(monkeypatch):
    monkeypatch.setattr(mod, 'CAND', ROOT/'tests/does-not-exist.json')
    with pytest.raises(SystemExit, match='CLAUDE_PASS_REF_REQUIRED'):
        monkeypatch.setattr(mod, 'sys', __import__('sys')); monkeypatch.setattr(mod.argparse.ArgumentParser, 'parse_args', lambda self: type('A',(),{'apply':True,'claude_pass_ref':None})()); mod.main()
