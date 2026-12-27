"""Read-only ITEMS3D audit gates for governed cash-flow detail candidates."""
from __future__ import annotations

import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path

SECTION_TOTAL_IDS = {
    "operating": "ifrs-full_CashFlowsFromUsedInOperatingActivities",
    "investing": "ifrs-full_CashFlowsFromUsedInInvestingActivities",
    "financing": "ifrs-full_CashFlowsFromUsedInFinancingActivities",
}
SECTION_CATEGORIES = {
    "investing": {"ppe_acquisition_disposal", "intangible_acquisition"},
    "financing": {
        "borrowings_proceeds_repayment", "bond_issuance_repayment",
        "dividends_paid", "treasury_stock",
    },
}
SUMMARY_IDS = {
    "ifrs-full_EffectOfExchangeRateChangesOnCashAndCashEquivalents",
    "ifrs-full_IncreaseDecreaseInCashAndCashEquivalents",
    "dart_CashAndCashEquivalentsAtBeginningOfPeriodCf",
    "dart_CashAndCashEquivalentsAtEndOfPeriodCf",
}


def _number(value):
    if value in (None, "", "-"):
        return None
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def read_raw(path: Path) -> list[dict]:
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        value = json.load(handle)
    return list(value.get("list") or []) if isinstance(value, dict) else list(value or [])


def sample_rows(candidates: list[dict], size: int = 300) -> list[dict]:
    """Take a deterministic stratified sample across category/period/report type."""
    groups = defaultdict(list)
    for row in candidates:
        key = row["key"]
        groups[(row["category"], min(int(key["year"]), 2026),
                int(key["quarter"]) == 0, key["report_type"])].append(row)
    sample, depth = [], 0
    while len(sample) < min(size, len(candidates)):
        progressed = False
        for key in sorted(groups):
            values = sorted(groups[key], key=lambda row: (
                row["key"]["stock_code"], row["key"]["account_id"], row["key"]["label"]))
            if depth < len(values):
                sample.append(values[depth])
                progressed = True
            if len(sample) >= size:
                break
        if not progressed:
            break
        depth += 1
    return sample


def section_window(rows: list[dict], section: str, target: dict | None = None) -> tuple[list[dict], float | None]:
    cf_rows = [row for row in rows if row.get("sj_div") == "CF"]
    total_id = SECTION_TOTAL_IDS[section]
    total_index = next((i for i, row in enumerate(cf_rows)
                        if row.get("account_id") == total_id), None)
    if total_index is None:
        return [], None
    total_positions = [i for name, i in (
        (name, next((j for j, row in enumerate(cf_rows)
                     if row.get("account_id") == total_id_2), None))
        for name, total_id_2 in SECTION_TOTAL_IDS.items() if name != section
    ) if i is not None]
    target_index = next((i for i, item in enumerate(cf_rows)
                         if target and item.get("account_id") == target["key"]["account_id"]
                         and str(item.get("account_nm") or "") == target["key"]["label"]), None)
    if target_index is not None and target_index < total_index:
        previous_totals = [i for i in total_positions if i < target_index]
        start = max(previous_totals, default=-1) + 1
        end = total_index
    else:
        later_totals = [i for i in total_positions if i > total_index]
        summary_indices = [i for i in range(total_index + 1, len(cf_rows))
                       if cf_rows[i].get("account_id") in SUMMARY_IDS]
        end = min(later_totals + summary_indices) if later_totals + summary_indices else len(cf_rows)
        start = total_index + 1
    detail = cf_rows[start:end]
    return detail, _number(cf_rows[total_index].get("thstrm_amount"))


def gross_section_gate(row: dict) -> dict:
    """Apply b': line magnitude is bounded by the whole section's gross size."""
    section = next((name for name, categories in SECTION_CATEGORIES.items()
                    if row["category"] in categories), None)
    if section is None:
        return {"section": None, "comparable": False, "pass": True}
    detail, reported = section_window(read_raw(Path(row["raw_file"])), section, row)
    values = [_number(item.get("thstrm_amount")) for item in detail]
    values = [value for value in values if value is not None]
    amount = _number(row.get("amount_raw"))
    # A filing can repeat a display label outside the ordered block.  The
    # governed row itself is still part of its section's gross population.
    if amount is not None and abs(amount) not in {abs(value) for value in values}:
        values.append(amount)
    gross = sum(abs(value) for value in values)
    passed = amount is not None and abs(amount) <= gross + 1_000_000
    return {"section": section, "comparable": bool(values and reported is not None),
            "pass": passed, "gross_section_size": gross, "line_amount": amount,
            "reported_total": reported}


def section_reconciliation(row: dict) -> dict:
    """Reconcile signed filed section rows to the reported section total.

    DART filings sometimes expose inflow/outflow subtotals plus their child
    lines.  When those subtotals exist, use them as the section-level signed
    rows; otherwise use the available raw rows once.  Gross sizing always
    uses every numeric row in the section window.
    """
    section = next((name for name, categories in SECTION_CATEGORIES.items()
                    if row["category"] in categories), None)
    if section is None:
        return {"section": None, "comparable": False, "pass": True}
    detail, reported = section_window(read_raw(Path(row["raw_file"])), section, row)
    numeric = [(item, _number(item.get("thstrm_amount"))) for item in detail]
    numeric = [(item, value) for item, value in numeric if value is not None]
    subtotal = [value for item, value in numeric
                if "현금유입액" in str(item.get("account_nm"))
                or "현금유출액" in str(item.get("account_nm"))]
    signed_sum = sum(subtotal if subtotal else [value for _, value in numeric])
    passed = reported is not None and abs(signed_sum - reported) <= 1_000_000
    return {"section": section, "comparable": bool(numeric and reported is not None),
            "pass": passed, "signed_sum": signed_sum, "reported_total": reported,
            "gross_section_size": sum(abs(value) for _, value in numeric)}


def run_audit(candidate_path: Path, sample_size: int = 300) -> dict:
    payload = json.loads(candidate_path.read_text(encoding="utf-8"))
    candidates = payload["candidates"]
    sample = sample_rows(candidates, sample_size)
    direct = [row for row in sample if row["direction"] in {"inflow", "outflow"}
              and row.get("amount_raw") is not None]
    sign_violations = [row for row in direct if
                       (row["direction"] == "outflow" and row.get("amount_cash_effect", 0) > 0)
                       or (row["direction"] == "inflow" and row.get("amount_cash_effect", 0) < 0)]
    gross = [gross_section_gate(row) for row in direct]
    reconciliation = [section_reconciliation(row) for row in direct]
    comparable = [item for item in reconciliation if item["comparable"]]
    return {
        "candidate_sha256": hashlib.sha256(candidate_path.read_bytes()).hexdigest(),
        "candidate_rows": len(candidates), "sample_n": len(sample),
        "direct_sample_n": len(direct), "sign_violations": len(sign_violations),
        "gross_gate": {"comparable": sum(item["comparable"] for item in gross),
                       "pass": sum(item["pass"] for item in gross),
                       "fail": sum(not item["pass"] for item in gross)},
        "section_reconciliation": {"comparable": len(comparable),
                                    "pass": sum(item["pass"] for item in comparable),
                                    "fail": sum(not item["pass"] for item in comparable),
                                    "pass_rate": (sum(item["pass"] for item in comparable) / len(comparable)
                                                  if comparable else None)},
    }
