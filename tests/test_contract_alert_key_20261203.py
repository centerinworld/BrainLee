import importlib.util
from datetime import date
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "contract_audit", Path(__file__).resolve().parents[1] / "scripts" / "data_contract_audit_20260925.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_key_ignores_counts_and_order_but_changes_with_check_set_and_week():
    key = mod.contract_alert_key(["a", "b"], date(2026, 12, 3))
    assert key == mod.contract_alert_key(["b", "a"], date(2026, 12, 4))
    assert key != mod.contract_alert_key(["a"], date(2026, 12, 3))
    assert key != mod.contract_alert_key(["a", "b"], date(2026, 12, 10))
