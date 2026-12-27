import pandas as pd
import runpy
import sys
import builtins

import data_collector


def test_save_financial_data_uses_bs_cash_over_cf_net_change(monkeypatch):
    sent = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            return None

    monkeypatch.setattr(data_collector.httpx, "post", lambda url, json=None, timeout=None: (sent.update(json), Resp())[1])
    monkeypatch.setattr(data_collector.fin_truth, "source_currency", lambda *args: "KRW")
    rows = [
        {"sj_div": "BS", "account_id": "ifrs-full_CashAndCashEquivalents", "account_nm": "현금및현금성자산", "thstrm_amount": "1000"},
        {"sj_div": "CF", "account_id": "ifrs-full_CashAndCashEquivalents", "account_nm": "현금및현금성자산의순증가(감소)", "thstrm_amount": "-300"},
        {"sj_div": "CF", "account_id": "dart_CashAndCashEquivalents", "account_nm": "기초현금및현금성자산", "thstrm_amount": "700"},
    ]
    collector = object.__new__(data_collector.DataCollector)
    collector.base_url = "http://test"

    collector._save_financial_data("000001", 2026, 1, False, pd.DataFrame(rows), report_type="CFS")

    assert sent["cash"] == 1000.0


def test_data_collector_stock_entrypoint_exercises_cash_writer(monkeypatch):
    sent = {}

    class Resp:
        status_code = 200

        def raise_for_status(self):
            return None

    monkeypatch.setattr(data_collector.httpx, "post", lambda url, json=None, timeout=None: (sent.update(json), Resp())[1])
    monkeypatch.setattr(data_collector.fin_truth, "source_currency", lambda *args: "KRW")
    rows = pd.DataFrame([
        {"sj_div": "BS", "account_id": "ifrs-full_CashAndCashEquivalents", "account_nm": "현금및현금성자산", "thstrm_amount": "1000"},
        {"sj_div": "CF", "account_id": "ifrs-full_CashAndCashEquivalents", "account_nm": "현금및현금성자산의순증가(감소)", "thstrm_amount": "-300"},
        {"sj_div": "CF", "account_id": "dart_CashAndCashEquivalents", "account_nm": "기초현금및현금성자산", "thstrm_amount": "700"},
    ])

    def run_ondemand(self, stock_code):
        self._save_financial_data(stock_code, 2026, 1, False, rows, report_type="CFS")

    original_build_class = builtins.__build_class__

    def build_class(*args, **kwargs):
        cls = original_build_class(*args, **kwargs)
        if args[0].__name__ == "DataCollector":
            cls.wait_for_server = lambda self: True
            cls.run_ondemand = run_ondemand
        return cls

    monkeypatch.setattr(builtins, "__build_class__", build_class)
    monkeypatch.setattr(sys, "argv", ["data_collector.py", "--stock", "000001"])

    try:
        runpy.run_path(data_collector.__file__, run_name="__main__")
    except SystemExit as exc:
        assert exc.code == 0

    assert sent["cash"] == 1000.0
