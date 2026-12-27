from scripts.review.dart_da_account_rules_20261106 import extract_da_value, select_da_rows
import fin_norm
import data_collector
import gzip
import json


def row(name, amount, sj_div='CF', sj_nm='현금흐름표 조정'):
    return {'account_nm': name, 'thstrm_amount': amount, 'sj_div': sj_div, 'sj_nm': sj_nm}


def test_realistic_account_name_variants_are_selected_from_cf_adjustments():
    assert extract_da_value([row('감가상각비와상각비', '416000000')]) == 416000000.0
    assert extract_da_value([row('유무형자산상각비', '5870000000')]) == 5870000000.0


def test_missing_or_non_cf_line_is_none_not_zero():
    assert extract_da_value([row('영업활동 조정항목', '0')]) is None
    assert extract_da_value([row('감가상각비', '123', sj_div='IS', sj_nm='손익계산서')]) is None


def test_component_rows_are_summed_and_unmatched_rows_do_not_contribute():
    rows = [row('감가상각비', '100'), row('무형자산상각비', '25'), row('상각후원가측정금융자산', '999')]
    assert select_da_rows(rows)['mode'] == 'base_plus_components'
    assert extract_da_value(rows) == 125.0


def test_q4_raw_lookup_falls_back_to_legacy_annual_q0(monkeypatch, tmp_path):
    monkeypatch.setattr(fin_norm, 'RAW_DART', tmp_path)
    path = tmp_path / '000001' / '2025_0_CFS.json.gz'
    path.parent.mkdir()
    path.write_bytes(b'')
    assert fin_norm.dart_raw_path('000001', 2025, 4, 'CFS') == path


def test_from_raw_uses_legacy_annual_q0_files(monkeypatch, tmp_path):
    monkeypatch.setattr(fin_norm, 'RAW_DART', tmp_path)
    obj = object.__new__(data_collector.DataCollector)
    obj.dart = None
    obj._fn_collected = set()
    obj._financial_exists = lambda *args, **kwargs: False
    path = tmp_path / '000001' / '2025_0_CFS.json.gz'
    path.parent.mkdir()
    path.write_bytes(gzip.compress(json.dumps([{'account_id': 'x'}]).encode()))
    plan = obj.collect_fundamentals('000001', dry_run=True, from_raw=True,
                                    raw_year=2025, raw_quarter=4)
    assert plan[0]['report_type'] == 'CFS'
    assert plan[0]['source_rows'] == 1
