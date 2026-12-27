#!/usr/bin/env python3
"""Build read-only candidates for governed DART cash-flow detail rows.

No database connection is opened and no canonical table is written.  Annual
files use ``quarter=0``.  ``amount_ytd`` is DART ``thstrm_amount``; when the
adjacent filing exists, ``amount_3m`` is the current YTD less the prior YTD
(annual is annual less Q3, i.e. the fourth-quarter flow).
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
from collections import defaultdict
from pathlib import Path

import sys
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import fin_norm  # noqa: E402

DEFAULT_RAW = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
DEFAULT_OUTPUT = Path(
    "/Volumes/Realtek_NVME/stock_dashboard/runtime/research_outputs/plan_20261120/ITEMS3/"
    "cash_flow_detail_candidates_20261123.json"
)
FILE_RE = re.compile(r"^(\d{4})_([0-3])_(CFS|OFS)\.json\.gz$")

# The IDs are deliberately explicit.  Label patterns are fallback only for
# DART's unstandardized ``-표준계정코드 미사용-`` rows.
GOVERNED_ACCOUNTS = {
    "working_capital_change": {
        "ids": {"dart_AdjustmentsForAssetsLiabilitiesOfOperatingActivities",
                "ifrs-full_IncreaseDecreaseInWorkingCapital"},
        "labels": ("운전자본", "영업활동으로 인한 자산부채의 변동", "순운전자본"),
    },
    "depreciation_amortization": {
        "ids": {"dart_AdjustmentsForDepreciationExpense",
                "ifrs-full_AdjustmentsForDepreciationExpense",
                "ifrs-full_AdjustmentsForDepreciationAndAmortisationExpense",
                "dart_AdjustmentsForAmortisationExpense",
                "ifrs-full_AdjustmentsForAmortisationExpense"},
        "labels": ("감가상각비", "무형자산상각비", "사용권자산상각비"),
    },
    "ppe_acquisition_disposal": {
        "ids": {"ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                "ifrs-full_ProceedsFromSalesOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"},
        "labels": ("유형자산의 취득", "유형자산의 처분"),
    },
    "intangible_acquisition": {
        "ids": {"ifrs-full_PurchaseOfIntangibleAssetsClassifiedAsInvestingActivities",
                "ifrs-full_ProceedsFromSalesOfIntangibleAssetsClassifiedAsInvestingActivities"},
        "labels": ("무형자산의 취득", "무형자산의 처분"),
    },
    "borrowings_proceeds_repayment": {
        "ids": {"dart_ProceedsFromLongTermBorrowings", "dart_ProceedsFromShortTermBorrowings",
                "ifrs-full_ProceedsFromCurrentBorrowings", "ifrs-full_RepaymentsOfBorrowingsClassifiedAsFinancingActivities",
                "ifrs-full_RepaymentsOfNoncurrentBorrowings", "dart_RepaymentsOfLongTermBorrowings",
                "dart_RepaymentsOfShortTermBorrowings", "dart_RepaymentsOfCurrentBorrowings",
                "dart_RepaymentsOfNoncurrentBorrowings"},
        "labels": ("차입금의 차입", "차입금의 상환", "차입금의 차입(상환)"),
    },
    "bond_issuance_repayment": {
        "ids": {"ifrs-full_ProceedsFromIssueOfBondsNotesAndDebentures",
                "ifrs-full_RepaymentsOfBondsNotesAndDebentures", "dart_ProceedsFromBonds",
                "dart_RepaymentsOfBonds", "dart_ProceedsFromConvertibleBonds",
                "dart_RepaymentOfConvertibleBonds", "dart_RepaymentsOfConvertibleBonds"},
        "labels": ("사채의 발행", "회사채의 발행", "사채의 상환", "회사채의 상환", "전환사채"),
    },
    "dividends_paid": {
        "ids": {"ifrs-full_DividendsPaid", "ifrs-full_DividendsPaidClassifiedAsFinancingActivities",
                "ifrs-full_DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities"},
        "labels": ("배당금의 지급",),
    },
    "treasury_stock": {
        "ids": {"dart_AcquisitionOfTreasuryShares", "dart_DispositionOfTreasuryShares",
                "ifrs-full_PaymentsToAcquireOrRedeemEntitysShares", "ifrs-full_PurchaseOfTreasuryShares",
                "ifrs-full_ProceedsFromSaleOrIssueOfTreasuryShares"},
        "labels": ("자기주식",),
    },
}


def classify_direction(category: str, account_id: str, label: str) -> str:
    """Return the governed cash direction for one filed detail line.

    Working-capital and D&A are deliberately ``filed``: their signs are
    adjustments, not direct cash movements.  Detail lines that are direct
    investing/financing movements are normalized to cash effect signs.
    """
    if category in {"working_capital_change", "depreciation_amortization"}:
        return "filed"
    # IDs are authoritative when a display label combines proceeds and
    # repayments (e.g. 차입금의 차입(상환)).
    if any(token in account_id for token in ("Proceeds", "Issue", "SaleOrIssue", "Disposition")):
        return "inflow"
    if any(token in account_id for token in ("Purchase", "PaymentsToAcquire", "Repay", "Repayment", "AcquisitionOfTreasury")):
        return "outflow"
    text = f"{account_id} {label}".replace(" ", "")
    if any(token in text for token in ("취득", "매입", "상환", "지급", "소각", "배당", "전환비용")):
        return "outflow"
    if any(token in text for token in ("처분", "매각", "매도", "발행", "차입", "증가", "매각대금")):
        return "inflow"
    if category == "treasury_stock":
        return "outflow" if "Disposition" not in account_id and "SaleOrIssue" not in account_id else "inflow"
    # Every governed investing/financing detail row has a cash direction;
    # working-capital and D&A are the only categories allowed to remain filed.
    if category in {"ppe_acquisition_disposal", "intangible_acquisition", "borrowings_proceeds_repayment", "bond_issuance_repayment", "dividends_paid", "treasury_stock"}:
        return "outflow"
    return "filed"


def classify_row(row: dict) -> tuple[str, str] | None:
    if row.get("sj_div") != "CF":
        return None
    account_id = str(row.get("account_id") or "")
    label = str(row.get("account_nm") or "")
    compact = label.replace(" ", "")
    for category, rule in GOVERNED_ACCOUNTS.items():
        if account_id in rule["ids"]:
            return category, classify_direction(category, account_id, label)
        if account_id == "-표준계정코드 미사용-" and any(token.replace(" ", "") in compact for token in rule["labels"]):
            return category, classify_direction(category, account_id, label)
    return None


def _read(path: Path) -> list[dict]:
    try:
        payload = gzip.decompress(path.read_bytes())
    except gzip.BadGzipFile:
        payload = path.read_bytes()
    value = json.loads(payload)
    return list(value.get("list") or []) if isinstance(value, dict) else list(value or [])


def _number(value):
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _fiscal_key(code: str, dart_year: int, dart_quarter: int) -> tuple[int, int]:
    try:
        return tuple(fin_norm.to_fiscal(code, dart_year, dart_quarter, is_annual=dart_quarter == 0))
    except Exception:
        return dart_year, dart_quarter


def _governed(row: dict) -> bool:
    return classify_row(row) is not None


def _rows_by_key(rows: list[dict]) -> dict[tuple[str, str], dict]:
    selected = {}
    for row in rows:
        if not _governed(row):
            continue
        key = (str(row.get("account_id") or ""), str(row.get("account_nm") or ""))
        selected.setdefault(key, row)
    return selected


def build_candidates(raw_root: Path = DEFAULT_RAW, since_year: int = 2000,
                     until_year: int | None = None, limit: int | None = None) -> dict:
    files: dict[tuple[str, str, int, int], Path] = {}
    for path in sorted(raw_root.glob("*/*.json.gz")):
        match = FILE_RE.match(path.name)
        if not match:
            continue
        dart_year, dart_q, report_type = int(match.group(1)), int(match.group(2)), match.group(3)
        code = path.parent.name
        year, quarter = _fiscal_key(code, dart_year, dart_q)
        if year < since_year or (until_year is not None and year > until_year):
            continue
        files[(code, report_type, year, quarter)] = path

    parsed = {key: _rows_by_key(_read(path)) for key, path in files.items()}
    candidates = []
    by_code_fs: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
    for code, fs, year, quarter in parsed:
        by_code_fs[(code, fs)].append((year, quarter))

    for key in sorted(parsed):
        code, report_type, year, quarter = key
        prior_key = (code, report_type, year, quarter - 1) if quarter in (2, 3) else None
        if quarter == 0:
            prior_key = (code, report_type, year, 3)
        current = parsed[key]
        prior = parsed.get(prior_key, {}) if prior_key else {}
        for account_label, row in sorted(current.items()):
            ytd = _number(row.get("thstrm_amount"))
            prior_ytd = _number(prior.get(account_label, {}).get("thstrm_amount"))
            amount_3m = ytd if quarter == 1 else (ytd - prior_ytd if ytd is not None and prior_ytd is not None else None)
            classification = classify_row(row)
            category, direction = classification
            raw_3m = amount_3m
            def cash_effect(value):
                if value is None or direction == "filed":
                    return value
                return -abs(value) if direction == "outflow" else abs(value)

            candidates.append({
                "key": {"stock_code": code, "year": year, "quarter": quarter,
                        "report_type": report_type, "account_id": account_label[0],
                        "label": account_label[1]},
                "amount_ytd": ytd,
                "amount_3m": amount_3m,
                "amount_raw": ytd,
                "amount_cash_effect": cash_effect(ytd),
                "amount_raw_3m": raw_3m,
                "amount_cash_effect_3m": cash_effect(raw_3m),
                "category": category,
                "direction": direction,
                "rcept_no": row.get("rcept_no"),
                "source": "dart_cf_raw",
                "raw_file": str(files[key]),
            })
            if limit and len(candidates) >= limit:
                break
        if limit and len(candidates) >= limit:
            break
    return {
        "mode": "dry-run",
        "db_writes": 0,
        "raw_root": str(raw_root),
        "governed_categories": sorted(GOVERNED_ACCOUNTS),
        "files_seen": len(files),
        "candidate_rows": len(candidates),
        "candidates": candidates,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW))
    parser.add_argument("--since-year", type=int, default=2000)
    parser.add_argument("--until-year", type=int)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args(argv)
    result = build_candidates(Path(args.raw_root), args.since_year, args.until_year, args.limit)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("mode", "db_writes", "files_seen", "candidate_rows", "raw_root")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
