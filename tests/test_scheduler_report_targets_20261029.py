from scheduler import disclosure_report_target, disclosure_dart_key, is_financial_report_name
import fin_norm

def test_corrected_half_year_report_maps_to_q2():
    assert disclosure_report_target('[기재정정]반기보고서 (2026.06)', '2026', None) == (2026, '11012')

def test_explicit_code_wins_for_corrected_report():
    assert disclosure_report_target('[기재정정] 분기보고서', 2026, '11014') == (2026, '11014')

def test_report_month_fills_missing_code_and_year():
    assert disclosure_report_target('[기재정정]분기보고서 (2026.03)') == (2026, '11013')
    assert disclosure_report_target('분기보고서 (2026.09)') == (2026, '11014')
    assert disclosure_report_target('반기보고서 (2026.08)') == (2026, '11012')

def test_unmapped_report_is_explicit():
    assert disclosure_report_target('주요사항보고서', 2026, None) is None
    assert not is_financial_report_name('주요사항보고서(유상증자결정)')
    assert is_financial_report_name('[기재정정]반기보고서 (2026.06)')

def test_non_december_fiscal_keys_match_fin_norm(monkeypatch):
    import fiscal_period
    months={'001720':3,'900120':6,'003610':9}
    monkeypatch.setattr(fiscal_period, 'fiscal_month', lambda code: months[code])
    monkeypatch.setattr(fiscal_period, 'is_reit', lambda code: False)
    for code in months:
        assert disclosure_dart_key(code, '반기보고서 (2026.06)', 2026, '11012') == fin_norm.dart_key_for_fiscal(code, 2026, 2)
