import importlib.util
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def load(rel, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_dart_extract_accepts_envelope_and_numeric_amounts():
    mod = load("scripts/review/financial_rereview_20261002.py", "rereview_numeric")
    rows = {"status": "000", "list": [
        {"sj_div": "IS", "account_id": "ifrs-full_Revenue",
         "account_nm": "매출액", "frmtrm_amount": 1234.5},
    ]}
    assert mod.extract(rows, "frmtrm_amount")["revenue"] == 1234.5
    assert mod.num({"bad": "shape"}) is None


def test_extra_account_filename_filter_is_fail_closed():
    mod = load("scripts/review/build_extra_accounts_20261005.py", "extra_accounts_year")
    assert mod.file_year("2024_0_OFS.json.gz") == 2024
    assert mod.file_year("r078_0_OFS.json.gz") is None


def test_backup_accepts_dart_api_envelope():
    mod = load("scripts/ops/backup_and_verify_dart_raw_daily.py", "dart_backup_shape")
    assert mod.payload_rows({"status": "000", "list": [{"rcept_no": "x"}]}) == [{"rcept_no": "x"}]
    assert mod.payload_rows([]) == []
