from scripts.review.build_field_verification_20261003 import (
    KPI_AREAS,
    fixed_expected_unresolved,
)


def test_fixed_expected_unresolved_handles_empty_depreciation_area():
    row = ("005930", 2025, 0, "CFS", "revenue", 1, 1, 1, "확정", "", None, None)

    result = fixed_expected_unresolved([row], {})

    assert set(result) == set(KPI_AREAS)
    assert result["감가상각"] == 0
