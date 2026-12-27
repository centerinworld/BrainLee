"""Canonical DART statement account matching for read/collection paths.

This module only classifies account metadata; it never reads or writes the DB.
Explicit IFRS account IDs win over labels, and owner-attributable net income is
kept separate from total/non-controlling/continuing-operation rows.
"""
from __future__ import annotations

import re

from statement_account_labels import TAX_EXPENSE_LABELS

_REVENUE_IDS = {"ifrs_Revenue", "ifrs-full_Revenue"}
_GROSS_PROFIT_IDS = {"ifrs_GrossProfit", "ifrs-full_GrossProfit"}
_COST_OF_SALES_IDS = {"ifrs_CostOfSales", "ifrs-full_CostOfSales"}
_PRETAX_IDS = {"ifrs_ProfitLossBeforeTax", "ifrs-full_ProfitLossBeforeTax", "dart_ProfitLossBeforeTax"}
_DISCONTINUED_OPS_IDS = {
    "ifrs_ProfitLossFromDiscontinuedOperations",
    "ifrs-full_ProfitLossFromDiscontinuedOperations",
    "dart_ProfitLossFromDiscontinuedOperations",
}
_TAX_IDS = {"ifrs-full_IncomeTaxExpenseContinuingOperations", "ifrs-full_IncomeTaxExpenseBenefit",
            "ifrs-full_IncomeTaxExpense", "dart_IncomeTaxExpense"}
_INTEREST_IDS = {"ifrs-full_InterestExpense", "dart_InterestExpenseFinanceExpense", "dart_InterestExpense"}
_OWNER_NI_ID_RE = re.compile(r"(?:ifrs|ifrs-full)_ProfitLossAttributableToOwnersOfParent$")
_WS_RE = re.compile(r"\s+")


def normalize_account_name(value: str | None) -> str:
    name = _WS_RE.sub("", str(value or "")).replace("·", "").strip()
    # DART non-standard labels sometimes carry an outline prefix such as
    # ``I.영업수익``. The prefix is presentation, not account semantics.
    return re.sub(r"^[IVX]+[.。]", "", name)


def resolve_statement_field(account_id: str | None, account_nm: str | None, *,
                            allow_total_net_income: bool = False) -> str | None:
    """Return a field only when unambiguous.

    ``ProfitLoss`` is accepted as owner-attributable only when the caller has
    inspected the complete statement and confirmed that no non-controlling
    interest account exists.  A bare row-level call remains fail-closed.
    """
    account_id = str(account_id or "").strip()
    name = normalize_account_name(account_nm)

    if account_id in _REVENUE_IDS:
        return "revenue"
    if account_id in _GROSS_PROFIT_IDS:
        return "gross_profit"
    if account_id in _COST_OF_SALES_IDS:
        return "cost_of_sales"
    if account_id in _PRETAX_IDS:
        return "pretax_income"
    if account_id in _DISCONTINUED_OPS_IDS:
        return "discontinued_ops_income"
    if account_id in _TAX_IDS:
        return "tax_expense"
    if account_id in _INTEREST_IDS:
        return "interest_expense"
    if _OWNER_NI_ID_RE.fullmatch(account_id):
        return "net_income"
    if allow_total_net_income and account_id in {"ifrs_ProfitLoss", "ifrs-full_ProfitLoss"}:
        return "net_income"

    if name in {"매출액", "매출", "영업수익", "수익(매출액)", "영업수익(매출액)", "순매출액"}:
        return "revenue"
    if name in {"매출총이익", "매출총이익(손실)", "매출총손익"}:
        return "gross_profit"
    if name in {"매출원가", "매출원가(손실)"}:
        return "cost_of_sales"
    if name in {"법인세차감전순이익", "법인세차감전순이익(손실)",
                "법인세비용차감전순이익", "법인세비용차감전순이익(손실)",
                "법인세비용차감전이익", "법인세비용차감전이익(손실)",
                "법인세비용차감전계속사업이익", "법인세비용차감전계속사업이익(손실)",
                "세전이익", "세전손익"}:
        return "pretax_income"
    if "중단영업" in name and any(token in name for token in ("이익", "손실", "손익")):
        return "discontinued_ops_income"
    if name in TAX_EXPENSE_LABELS:
        return "tax_expense"
    if name in {"이자비용", "이자비용(금융비용)", "금융비용중이자비용"}:
        return "interest_expense"
    if account_id in {"ifrs-full_GrossProfit", "ifrs_GrossProfit"} or name in {"매출총이익", "GrossProfit"}:
        return None
    if any(token in name for token in ("기타영업수익", "금융수익", "계속영업", "중단영업")):
        return None

    owner_label = (
        "지배기업의소유주에게귀속" in name
        or "지배주주" in name
        or "지배기업소유주지분" in name
        or "지배기업소유주귀속" in name
    )
    ni_label = "당기순이익" in name or "당기순손익" in name or "순이익(손실)" in name
    if owner_label and ni_label and "비지배" not in name:
        return "net_income"
    return None
