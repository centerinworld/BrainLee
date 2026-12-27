import gzip
import json

import pandas as pd

import data_collector
import fin_norm


def test_raw_response_is_saved_once_without_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(fin_norm, "RAW_DART", tmp_path)
    monkeypatch.setattr(fin_norm, "dart_key_for_fiscal", lambda code, year, quarter: (year, quarter))
    rows = [{"account_id": "ifrs-full_ProfitLoss", "thstrm_amount": "10"}]
    assert data_collector.DataCollector._save_dart_raw_response("000080", 2026, 2, "OFS", rows)
    assert not data_collector.DataCollector._save_dart_raw_response("000080", 2026, 2, "OFS", [{"changed": 1}])
    path = next(tmp_path.rglob("*_OFS.json.gz"))
    assert json.loads(gzip.decompress(path.read_bytes())) == rows


def test_account_id_priority_and_report_type(monkeypatch):
    sent = {}

    class Resp:
        def raise_for_status(self):
            return None

    def post(_url, json, timeout):
        sent.update(json)
        return Resp()

    monkeypatch.setattr(data_collector.httpx, "post", post)
    obj = object.__new__(data_collector.DataCollector)
    obj.base_url = "http://test"
    df = pd.DataFrame([
        {"account_id": "ifrs-full_ProfitLoss", "account_nm": "당기순이익", "thstrm_amount": "100"},
        {"account_id": "ifrs-full_ProfitLossAttributableToOwnersOfParent", "account_nm": "지배기업소유주지분", "thstrm_amount": "90"},
    ])
    obj._save_financial_data("000080", 2026, 3, False, df, report_type="CFS")
    assert sent["report_type"] == "CFS"
    assert sent["net_income"] == 90.0
