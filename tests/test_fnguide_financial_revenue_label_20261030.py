import gzip
import json

from scripts.review import compare_db_vs_fnguide_raw_20261003 as mod


def test_parse_code_maps_operating_revenue_to_revenue(tmp_path, monkeypatch):
    root = tmp_path / "wcomp" / "019570"
    root.mkdir(parents=True)
    header = [{"YYMM": "2023/12", "CD": "C2023"}]
    income = [{"NAME": "영업수익", "C2023": "123.45"}]
    blob = {"dataset": {"header": header, "data": income}}
    (root / "20261030_C_Y_getFinIncome.json.gz").write_bytes(gzip.compress(json.dumps(blob, ensure_ascii=False).encode()))
    monkeypatch.setattr(mod, "RAW", tmp_path / "wcomp")
    parsed, _ = mod.parse_code("019570")
    assert parsed[(2023, 0, "CFS")]["revenue"] == 12_345_000_000.0


def test_parse_code_maps_parenthesized_financial_revenue(tmp_path, monkeypatch):
    root = tmp_path / "wcomp" / "104830"
    root.mkdir(parents=True)
    header = [{"YYMM": "2023/12", "CD": "C2023"}]
    income = [{"NAME": "매출액 (수익)", "C2023": "10.00"}]
    blob = {"dataset": {"header": header, "data": income}}
    (root / "20261030_C_Y_getFinIncome.json.gz").write_bytes(gzip.compress(json.dumps(blob, ensure_ascii=False).encode()))
    monkeypatch.setattr(mod, "RAW", tmp_path / "wcomp")
    parsed, _ = mod.parse_code("104830")
    assert parsed[(2023, 0, "CFS")]["revenue"] == 1_000_000_000.0
