import pandas as pd
from data_collector import DataCollector

class Dart:
    def __init__(self): self.calls=[]
    def finstate_all(self, code, year, report, fs_div):
        self.calls.append((year,report,fs_div))
        return pd.DataFrame([{'account_id':'x','account_nm':'매출액','thstrm_amount':'1'}])

def test_late_q2_report_targets_collects_q2_only(monkeypatch):
    obj=object.__new__(DataCollector);obj.dart=Dart();obj._fn_collected=set()
    obj._get_latest_disclosed_quarter=lambda:(2026,3)
    obj._financial_exists=lambda *a,**k:False
    plan=obj.collect_fundamentals('000080',latest_only=True,dry_run=True,report_targets=[(2026,'11012')])
    assert {(p['year'],p['quarter']) for p in plan} == {(2026,2)}
    assert {x[1] for x in obj.dart.calls} == {'11012'}

def test_correction_reuses_same_report_period():
    obj=object.__new__(DataCollector);obj.dart=Dart();obj._fn_collected=set()
    obj._get_latest_disclosed_quarter=lambda:(2026,3)
    obj._financial_exists=lambda *a,**k:False
    plan=obj.collect_fundamentals('000080',latest_only=True,dry_run=True,report_targets=[(2026,'11012')])
    assert len(plan)==2 and all(p['quarter']==2 for p in plan)
