import ast
from collectors.dart_insider_collector import parse_insider_item
from scripts.collect_dart_dividends import parse_items


def test_insider_known_rate_cases_preserve_raw_and_calculate_change():
    for rate, expected in [("5", 5.0), ("-4.98", -4.98)]:
        out = parse_insider_item({'sp_stock_lmp_cnt': '100', 'sp_stock_lmp_irds_cnt': rate, 'sp_stock_lmp_irds_rate': rate})
        assert out['raw_sp_stock_lmp_irds_rate'] == rate
        assert out['change_rate_pct'] == expected
        assert len(out['source_text_hash']) == 64


def test_dividend_003470_style_common_stock_selection():
    out = parse_items([
        {'se': ' 주당  현금배당금 ', 'thstrm': '180', 'stock_knd': '보통주', 'stlm_dt': '2022-12-31'},
        {'se': '주당 현금배당금', 'thstrm': '230', 'stock_knd': '우선주', 'stlm_dt': '2022-12-31'},
        {'se': '배당성향', 'thstrm': '12.3', 'stock_knd': '보통주', 'stlm_dt': '2022-12-31'},
    ], 'x', '2022')
    assert out['dps_krw'] == 180.0
    assert out['parse_status'] == 'ok'
    assert out['parser_version'].startswith('dividend_v2')
