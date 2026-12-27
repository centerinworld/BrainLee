from basis_policy import holding_company_preferred_report_type


def test_holding_company_anomaly_does_not_write_ofs_without_filing_evidence():
    assert holding_company_preferred_report_type(
        cfs_confirmed=False, separate_only_confirmed=False
    ) is None


def test_confirmed_filing_basis_wins():
    assert holding_company_preferred_report_type(
        cfs_confirmed=True, separate_only_confirmed=False
    ) == "CFS"
    assert holding_company_preferred_report_type(
        cfs_confirmed=False, separate_only_confirmed=True
    ) == "OFS"
