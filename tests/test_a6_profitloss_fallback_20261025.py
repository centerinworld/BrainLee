from scripts.review.audit_a6_profitloss_fallback_20261025 import classify_window, basis_from_path


def _row(year, basis="CFS", nci=None):
    nci = nci or []
    return {"year": year, "missing_basis": [],
            "nci_accounts_by_basis": {basis: nci}}


def test_ofs_missing_does_not_make_cfs_unknown():
    rows = [_row(2022), _row(2023), _row(2024)]
    for row in rows:
        row["missing_basis"] = ["OFS"]
    assert classify_window(rows, "CFS") == "FALLBACK_ELIGIBLE_NO_NCI_IN_WINDOW"


def test_target_basis_missing_is_unknown():
    rows = [_row(2022), _row(2023), _row(2024)]
    rows[1]["missing_basis"] = ["CFS"]
    assert classify_window(rows, "CFS") == "UNKNOWN_MISSING_SOURCE"


def test_nci_in_next_year_blocks_fallback_for_window():
    rows = [_row(2022), _row(2023, nci=[{"account_id": "ifrs_NCI"}]), _row(2024)]
    assert classify_window(rows, "CFS") == "FALLBACK_INELIGIBLE_NCI_IN_WINDOW"


def test_unknown_basis_is_fail_closed():
    assert classify_window([_row(2022)], None) == "UNKNOWN_BASIS"


def test_basis_is_extracted_from_cfs_and_ofs_paths():
    assert basis_from_path("2022_0_CFS.json.gz") == "CFS"
    assert basis_from_path("2022_0_OFS.json.gz") == "OFS"
    assert basis_from_path("comparative_statement.json.gz") is None
