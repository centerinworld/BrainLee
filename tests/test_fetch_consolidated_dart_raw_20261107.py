import importlib.util
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "scripts/review/fetch_consolidated_dart_raw_20261107.py"
SPEC = importlib.util.spec_from_file_location("fetch_consolidated", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_report_code_to_q_uses_reader_naming():
    assert {code: MODULE.report_code_to_q(code) for code in ("11011", "11013", "11012", "11014")} == {
        "11011": "0", "11013": "1", "11012": "2", "11014": "3"
    }


def test_report_code_to_q_rejects_unknown_code():
    try:
        MODULE.report_code_to_q("99999")
    except ValueError as exc:
        assert "99999" in str(exc)
    else:
        raise AssertionError("unknown report code must fail closed")


def test_fetch_writes_only_to_explicit_raw_root(tmp_path, monkeypatch):
    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"status": "000", "list": [{"account_nm": "매출액", "thstrm_amount": "1"}]}

    monkeypatch.setattr(MODULE.api_limiter, "get", lambda *args, **kwargs: Response())
    item = {"stock_code": "000001", "year": 2026, "report_code": "0", "report_type": "CFS"}
    result = MODULE._fetch(item, {"000001": "corp"}, "DART_API_KEY", "secret", tmp_path / "staging")
    assert result["status"] == "SAVED"
    assert (tmp_path / "staging/000001/2026_0_CFS.json.gz").exists()
