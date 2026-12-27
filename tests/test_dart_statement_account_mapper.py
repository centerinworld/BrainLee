import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "dart_statement_account_mapper",
    Path(__file__).parents[1] / "collectors/dart_statement_account_mapper.py",
)
_MODULE = importlib.util.module_from_spec(_SPEC)
assert _SPEC.loader is not None
_SPEC.loader.exec_module(_MODULE)
resolve_statement_field = _MODULE.resolve_statement_field


def test_revenue_id_and_label_variants():
    assert resolve_statement_field("ifrs-full_Revenue", "영업수익") == "revenue"
    assert resolve_statement_field("-표준계정코드 미사용-", "수익(매출액)") == "revenue"


def test_owner_attributable_net_income_id_and_label_variants():
    assert resolve_statement_field(
        "ifrs-full_ProfitLossAttributableToOwnersOfParent", "당기순이익"
    ) == "net_income"
    assert resolve_statement_field(
        "-표준계정코드 미사용-", "지배기업소유주지분순이익(손실)"
    ) == "net_income"
    assert resolve_statement_field(
        "-표준계정코드 미사용-", "지배기업소유주지분"
    ) is None


def test_outline_prefix_on_operating_revenue_is_presentation_only():
    assert resolve_statement_field(None, "I. 영업수익") == "revenue"
    assert resolve_statement_field(
        "-표준계정코드 미사용-", "지배기업의 소유주에게 귀속되는 당기순이익(손실)"
    ) == "net_income"


def test_ambiguous_net_income_rows_are_not_promoted():
    assert resolve_statement_field("ifrs-full_ProfitLoss", "당기순이익(손실)") is None
    assert resolve_statement_field(
        "ifrs-full_ProfitLossAttributableToNoncontrollingInterests", "비지배지분"
    ) is None
    assert resolve_statement_field("custom", "계속영업당기순이익") is None


def test_total_profitloss_requires_statement_level_nci_context():
    assert resolve_statement_field("ifrs-full_ProfitLoss", "당기순이익(손실)") is None
    assert resolve_statement_field(
        "ifrs-full_ProfitLoss", "당기순이익(손실)", allow_total_net_income=True
    ) == "net_income"
    # A statement containing an NCI row must remain unmatched when the parent row
    # is absent; the caller therefore does not pass allow_total_net_income.
    assert resolve_statement_field(
        "ifrs-full_ProfitLossAttributableToNoncontrollingInterests", "비지배지분"
    ) is None


def test_gross_profit_is_never_revenue():
    assert resolve_statement_field("ifrs-full_GrossProfit", "매출총이익") == "gross_profit"
    assert resolve_statement_field("custom", "GrossProfit") is None
    assert resolve_statement_field("custom", "매출총이익") == "gross_profit"


def test_ptax_tax_and_discontinued_variants_are_mapped():
    assert resolve_statement_field("custom", "법인세비용차감전계속사업이익") == "pretax_income"
    assert resolve_statement_field(
        "ifrs-full_IncomeTaxExpenseContinuingOperations", "법인세비용(수익)"
    ) == "tax_expense"
    assert resolve_statement_field("custom", "법인세수익(비용)") == "tax_expense"
    assert resolve_statement_field(
        "ifrs-full_ProfitLossFromDiscontinuedOperations", "중단영업이익(손실)"
    ) == "discontinued_ops_income"
