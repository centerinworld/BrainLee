from collectors.dart_risk_signal_collector import classify_report, classify_severity, collect_from_disclosures, parse_core


def test_classifies_and_parses_core_fields():
    body = "감사인: 가나다회계법인 감사의견: 적정의견 소송가액 1,234,000,000원"
    assert "audit_opinion" in classify_report("사업보고서", body)
    assert "auditor_change" in classify_report("감사인 변경", body)
    assert parse_core(body)["amount_krw"] == 1234000000
    assert parse_core(body)["audit_opinion"] == "적정의견"


def test_dry_run_is_idempotent_shape_and_uses_rcept_no():
    rows = [{"rcept_no": "20261030000001", "stock_code": "000080", "report_nm": "횡령배임"}]
    result = collect_from_disclosures(rows, lambda _: "손해액 10,000원", dry_run=True)
    assert result["planned"] == 1
    assert result["risk_types"] == ["embezzlement"]


def test_document_fetcher_receives_only_backfill_pool(monkeypatch):
    seen = []
    def fetcher(_rcept_no, *, quota_keys=None):
        seen.append(quota_keys)
        return "횡령"
    collect_from_disclosures(
        [{"rcept_no": "r1", "stock_code": "000080", "report_nm": "횡령"}],
        fetcher, quota_keys=["KEY3", "KEY4"], dry_run=True,
    )
    assert seen == [["KEY3", "KEY4"]]


def test_severity_rules_cover_high_medium_and_info():
    assert classify_severity("audit_opinion", audit_opinion="부적정의견")[0] == "high"
    assert classify_severity("audit_opinion", audit_opinion="한정의견")[0] == "medium"
    assert classify_severity("audit_opinion", audit_opinion="적정의견")[0] == "info"
    assert classify_severity("embezzlement")[0] == "high"
    assert classify_severity("management_designation", report_nm="투자경고")[0] == "medium"
    assert classify_severity("management_designation", report_nm="투자주의")[0] == "low"
    assert classify_severity("lawsuit", source_excerpt="자기자본 대비 15%", amount_krw=1)[0] == "medium"
