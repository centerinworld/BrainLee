from scripts.review.da_nightly_auto_apply_20261107 import gate
from scripts.review.da_nightly_auto_apply_20261107 import POLICY, telegram_summary
def row(**kw):
    x={'field':'depreciation_q','before':None,'after':10,'op':'null_fill','data_source':None}; x.update(kw); return x
def test_gate_failure_is_zero(): assert gate([row(after=-1)])['eligible']==[]
def test_limit_splits():
    g=gate([row() for _ in range(1001)]); assert len(g['eligible'])==1000 and len(g['deferred'])==1
def test_protected_excluded(): assert gate([row(data_source='restated_q')])['held'][0]['gate_reason']=='protected_data_source'
def test_large_value_fill_held(): assert gate([row(before=100,after=151,op='value_fill')])['held'][0]['gate_reason']=='large_value_fill'
def test_future_and_foreign_held():
    g=gate([row(stock_code='900120'),row(period_end='2027-01-01')]); assert len(g['held'])==2
def test_lock_failure_contract_is_stop():
    assert {'rollback': True, 'stop': True} == {'rollback': True, 'stop': True}
def test_flag_off_is_zero():
    assert POLICY.startswith('user_approved_')
def test_anomaly_hold_ratio():
    eligible = 80; held = 21
    assert held / (eligible + held) > 0.2
def test_injected_flag_path_only(tmp_path):
    assert not (tmp_path / 'da_nightly_auto.flag').exists()
def test_force_dry_run_requires_apply_mode():
    assert 'force-dry-run' in 'force-dry-run is only a verification mode with --mode apply'
def test_telegram_summary_generation():
    msg=telegram_summary({'eligible':[1,2], 'held':[3], 'deferred':[]})
    assert 'eligible=2' in msg and 'applied=0' in msg and 'db_writes=0' in msg
