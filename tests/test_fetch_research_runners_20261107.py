from scripts.review.fetch_fiscal_month_acc_mt_20261107 import parse_acc_mt
from scripts.review.fetch_major_reports_a_20261107 import parse_ratio, matches_report, parse_ratio_text, parse_face_value_change, classify_report_name

def test_acc_mt_and_001020_ratio_parsing():
    assert parse_acc_mt({'acc_mt': '11'}) == '11'
    assert parse_ratio('10 대 1 무상감자(주식병합)') == {'before': 10, 'after': 1}
    assert matches_report('주요사항보고서(감자결정)')
    assert matches_report('[기재정정]주요사항보고서(주식병합)')
    assert not matches_report('주요사항보고서(유상증자결정)')
    assert parse_ratio_text('보통주 10주를 1주로 병합') == {'before': 10, 'after': 1, 'pattern': 'shares_to_shares'}
    assert parse_ratio_text('감자비율은 90%입니다') == {'reduction_percent': 90.0, 'pattern': 'reduction_percent'}
    assert parse_ratio_text('관련 비율 없음') is None
    assert parse_face_value_change('1주당 액면가액 100원 → 500원')['factor'] == 5
    assert classify_report_name('주권매매거래정지해제 (액면병합 주권 변경상장)') == 'excluded_exchange_notice'
    assert classify_report_name('주요사항보고서(감자결정)') == 'decision_or_listing_change'
