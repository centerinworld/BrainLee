import pytest, subprocess, sys
from scripts.review.apply_da_fnguide_quarterly_20261030 import plan

class C:
    def __init__(self, values): self.values=values
    def execute(self, sql, args):
        class R:
            def __init__(self,v): self.v=v
            def fetchone(self): return self.v
        return R(self.values.get(args[0]))

def rows(q3=(10,20), cum=(10,30), current=None, annual=100):
    out=[]
    for q,v in enumerate(q3,1): out.append({'id':q,'table':'cash_flow_data','field':'depreciation_q','stock_code':'1','year':2026,'quarter':q,'row_kind':'quarter_3m','current_value':current,'correction_value':v,'fg_annual_2025':annual,'group_key':'g'})
    for q,v in enumerate(cum,1): out.append({'id':10+q,'table':'cash_flow_data','field':'depreciation','stock_code':'1','year':2026,'quarter':q,'row_kind':'quarter_cumulative','current_value':current,'correction_value':v,'group_key':'g'})
    return out

def test_cum_fail():
    r=rows(cum=(10,99)); _,held,_=plan(C({i:(None,) for i in range(1,20)}),r); assert held['CUM_FAIL']==1

def test_negative_da():
    r=rows(q3=(-1,20)); _,held,_=plan(C({i:(None,) for i in range(1,20)}),r); assert held['NEGATIVE_DA']==1

def test_fg_sanity_holds_90_percent_of_annual():
    r=rows(q3=(90,20), cum=(90,110), annual=100)
    for x in r: x['year']=2025
    _,held,_=plan(C({i:(None,) for i in range(1,20)}),r); assert held['FG_SANITY']==1

def test_db_annual_sized_but_fg_normal_is_not_large_change():
    r=rows(q3=(25,25), cum=(25,50), annual=100, current=3_000_000_000); _,held,changes=plan(C({i:(3_000_000_000,) for i in range(1,20)}),r); assert not held and changes

def test_drift():
    r=rows(current=1); _,held,_=plan(C({i:(3_000_000,) for i in range(1,20)}),r); assert held['DRIFT']==1

def test_apply_requires_pass_ref():
    p=subprocess.run([sys.executable,'scripts/review/apply_da_fnguide_quarterly_20261030.py','--apply'],capture_output=True,text=True)
    assert p.returncode != 0 and 'CLAUDE_PASS_REF_REQUIRED' in (p.stdout+p.stderr)
