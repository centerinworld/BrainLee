import sys
import types
import ast
from pathlib import Path

import pandas as pd


def test_main_dart_writer_uses_canonical_parent_equity(monkeypatch):
    import fin_norm
    import schemas
    import fiscal_period
    monkeypatch.setattr(fiscal_period, "to_fiscal",
                        lambda stock_code, year, quarter, annual: (year, quarter))

    source = (Path(__file__).parents[1] / "main.py").read_text()
    tree = ast.parse(source)
    function = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef)
                    and node.name == "_collect_dart_to_db")

    class Field:
        def __eq__(self, other):
            return self

        def is_(self, other):
            return self

    class FinancialData:
        stock_code = year = quarter = is_annual = data_source = Field()

    captured = []
    namespace = {
        "models": types.SimpleNamespace(FinancialData=FinancialData),
        "schemas": schemas,
        "crud": types.SimpleNamespace(
            upsert_financial_data=lambda db, fin: captured.append(fin)),
        "logger": types.SimpleNamespace(info=lambda *a, **k: None,
                                         warning=lambda *a, **k: None,
                                         error=lambda *a, **k: None,
                                         debug=lambda *a, **k: None),
        "_get_latest_disclosed_quarter": lambda: (2026, 1),
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]),
                 "main.py:_collect_dart_to_db", "exec"), namespace)
    collect = namespace["_collect_dart_to_db"]

    class Query:
        def filter(self, *args):
            return self

        def first(self):
            return None

    class DB:
        def query(self, *args):
            return Query()

    rows = pd.DataFrame([
        {"sj_div": "BS", "account_id": "ifrs-full_Equity",
         "account_nm": "자본총계", "thstrm_amount": "293980681007"},
        {"sj_div": "BS", "account_id": "ifrs-full_EquityAttributableToOwnersOfParent",
         "account_nm": "지배기업의 소유주에게 귀속되는 자본", "thstrm_amount": "293601005107"},
        {"sj_div": "BS", "account_id": "ifrs-full_EquityAndLiabilities",
         "account_nm": "부채와자본총계", "thstrm_amount": "500000000000"},
    ])

    class Dart:
        def finstate_all(self, stock_code, year, rcode, fs_div=None):
            return rows if rcode == "11013" and fs_div == "CFS" else pd.DataFrame()

        def finstate(self, *args, **kwargs):
            return pd.DataFrame()

    monkeypatch.setitem(sys.modules, "dart_key_manager", types.SimpleNamespace(
        RotatingOpenDartReader=lambda: Dart()))
    monkeypatch.setitem(sys.modules, "collectors.dart_collector", types.SimpleNamespace(
        _apply_parent_basis=lambda fn_data, values: None))
    assert collect("067630", DB(), latest_only=True) == 2
    assert captured[0].total_equity == 293601005107
