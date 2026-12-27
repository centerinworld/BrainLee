import pandas as pd

import collect_dart_financial_batch as batch
import data_collector


def _row(aid, value, name="당기순이익(손실)"):
    return {"sj_nm": "손익계산서", "sj_div": "CIS", "account_nm": name,
            "account_id": aid, "thstrm_amount": str(value),
            "thstrm_add_amount": "999999"}


def test_parse_finstate_parent_priority_is_independent_of_row_order():
    total = _row("ifrs-full_ProfitLoss", -2412770060)
    parent = _row("ifrs-full_ProfitLossAttributableToOwnersOfParent", -2538843893,
                  "지배기업의 소유주에게 귀속되는 당기순이익(손실)")
    assert batch._parse_finstate(pd.DataFrame([total, parent]))["net_income"] == -2538843893
    assert batch._parse_finstate(pd.DataFrame([parent, total]))["net_income"] == -2538843893


def test_q3_writer_uses_three_month_column_not_cumulative():
    sent = {}
    class Resp:
        def raise_for_status(self):
            pass
    data_collector.httpx.post = lambda url, json=None, timeout=None: (sent.update(json), Resp())[1]
    data_collector.fin_truth.source_currency = lambda *a: "KRW"
    collector = object.__new__(data_collector.DataCollector)
    collector.base_url = "http://test"
    rows = pd.DataFrame([_row("ifrs-full_ProfitLoss", -100),
                         {**_row("ifrs-full_ProfitLossAttributableToOwnersOfParent", -90),
                          "thstrm_amount": "-90", "thstrm_add_amount": "-900"}])
    data_collector.DataCollector._save_financial_data(collector, "009450", 2026, 3, False, rows, report_type="CFS")
    assert sent["net_income"] == -90
