import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts" / "collect_fnguide_quarterly_snapshot_20260926.py"
spec = importlib.util.spec_from_file_location("fnguide_quarterly_collector", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_common_name_ending_woo_is_not_preferred():
    for code, name in (("294090", "이오플로우"), ("458650", "성우"), ("159910", "에코글로우")):
        assert module.is_common_stock_target(code, name, None)


def test_alphanumeric_common_code_is_included():
    assert module.is_common_stock_target("0004V0", "엔비알모션", None)


def test_preferred_and_spac_codes_are_excluded():
    assert not module.is_common_stock_target("00088K", "삼성전자우", None)
    assert not module.is_common_stock_target("28513K", "스팩", None)
    assert not module.is_common_stock_target("123450", "예시스팩", None)

