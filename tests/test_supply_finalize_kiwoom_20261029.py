import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_finalize_scope_accepts_alphanumeric_six_character_codes():
    mod = _load("supply_finalize", ROOT / "scripts/review/apply_supply_finalize_kiwoom_20261029.py")
    import re
    assert re.fullmatch(mod.CODE_PATTERN, "0001A0")
    assert re.fullmatch(mod.CODE_PATTERN, "0004V0")
    assert not re.fullmatch(mod.CODE_PATTERN, "12345")


def test_supply_metric_foreign_value_is_kiwoom_foreign_sum():
    mod = _load("supply_metric", ROOT / "scripts/review/record_supply_quality_metric_daily_20261029.py")

    class FakeConn:
        def execute(self, sql, params=()):
            class R:
                def fetchall(self):
                    if "SELECT bas_dt" in sql:
                        return [("20261029",)]
                    return [("0001A0", "2026-10-29", 100, 30, -40, 100, 20, 10, -40)]
            return R()

    measured = mod.measure(FakeConn())
    assert measured["matched"] == 3
    assert measured["failed"] == 0


def test_finalize_run_id_is_date_scoped():
    mod = _load("supply_finalize_run_ids", ROOT / "scripts/review/apply_supply_finalize_kiwoom_20261029.py")
    assert mod.run_id_for_date("2026-10-29") != mod.run_id_for_date("2026-10-30")
    assert mod.run_id_for_date("2026-10-29") == mod.run_id_for_date("20261029")


def test_finalize_same_date_is_idempotent_key():
    mod = _load("supply_finalize_idempotency", ROOT / "scripts/review/apply_supply_finalize_kiwoom_20261029.py")
    first = mod.run_id_for_date("2026-10-29")
    second = mod.run_id_for_date("2026-10-29")
    assert first == second


def test_finalize_scope_includes_korean_market_labels():
    mod = _load("supply_finalize_market_scope", ROOT / "scripts/review/apply_supply_finalize_kiwoom_20261029.py")
    assert {"KOSPI", "KOSDAQ", "유가증권", "코스닥"}.issubset(set(mod.MARKET_VALUES))


def test_refetch_scope_has_date_scoped_idempotency_key():
    mod = _load("supply_finalize_refetch_scope", ROOT / "scripts/review/apply_supply_finalize_kiwoom_20261029.py")
    assert mod.run_id_for_date("2026-10-29", "alphanumeric_refetch_20261030") != mod.run_id_for_date("2026-10-30", "alphanumeric_refetch_20261030")
    assert mod.run_id_for_date("2026-10-29", "alphanumeric_refetch_20261030") == mod.run_id_for_date("20261029", "alphanumeric_refetch_20261030")
    assert mod.run_id_for_date("2026-10-29", "alphanumeric_refetch_20261030") != mod.run_id_for_date("2026-10-29")
