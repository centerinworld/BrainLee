from scripts.review.fetch_fnguide_raw_20261003 import _valid_valuation_html, VALUATION_BASE


def test_valuation_url_uses_real_snapshot_case_and_code_parameter():
    assert "SVD_Main.asp" in VALUATION_BASE
    assert "gicode=A" in VALUATION_BASE


def test_error_page_is_not_a_valuation_document():
    body = "<title>FnGuide,Your Best Financial Guide</title>페이지가 없습니다"
    assert _valid_valuation_html(body.encode("euc-kr")) is False


def test_valuation_document_requires_metric_rows():
    body = "<title>Snapshot</title><div>EPS</div><div>BPS</div><div>PER</div><div>PBR</div><div>ROE</div>"
    assert _valid_valuation_html(body.encode("euc-kr")) is True
