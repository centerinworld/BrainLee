import json

from scripts.review.register_explained_exceptions_20261009 import _load_fixed170_d1


def test_fixed170_input_accepts_only_existing_d1_types(tmp_path):
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({"cells": [
        {"stock_code": "000001", "year": 2025, "quarter": 0, "report_type": "CFS", "field": "revenue",
         "action": "(b) 설명된 예외 등록 후보", "exception_type": "FNGUIDE_TOTAL_BASIS", "db_value": 1, "fnguide_value": 2},
        {"stock_code": "000002", "year": 2025, "quarter": 0, "report_type": "CFS", "field": "revenue",
         "action": "(b) 설명된 예외 등록 후보", "exception_type": "NEW_TYPE", "db_value": 1, "fnguide_value": 2},
        {"stock_code": "000003", "year": 2025, "quarter": 0, "report_type": "CFS", "field": "revenue",
         "action": "(c) 판단 불가", "exception_type": "FNGUIDE_ONLY_DIFF"},
    ]}), encoding="utf-8")
    reg, stats = _load_fixed170_d1(str(p))
    assert len(reg) == 1
    assert reg[0][5] == "FNGUIDE_TOTAL_BASIS"
    assert stats["input_b_candidates"] == 2
    assert stats["accepted_d1"] == 1
    assert stats["rejected:NEW_TYPE"] == 1
    assert stats["rejected"] == 1
