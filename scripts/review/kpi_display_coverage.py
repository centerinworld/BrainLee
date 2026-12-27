"""Coverage accounting using API row identity and explicit statement basis."""

import csv
import json
import math
import struct
import calendar
from functools import lru_cache
from pathlib import Path
from datetime import date

from scripts.ops.guarded_cell_apply import float32

DISPLAYED_FIELDS = ("revenue", "operating_profit", "gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "interest_expense", "net_income", "total_assets", "total_liabilities", "total_equity", "cash", "eps", "bps", "dps")
TOLERANCE = 2_000_000
DART_CONFIRMED_FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")
DART_EXTENDED_FIELDS = ("gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "cash", "eps")
PER_SHARE_FIELDS = frozenset({"eps", "bps"})
FLOAT4_FIELDS = frozenset({"gross_profit", "cost_of_sales", "pretax_income", "tax_expense", "interest_expense"})
SNAPSHOT_SOURCE_FIELDS = frozenset({"eps", "bps", "cash"})
REQUIRED_CASH_SOURCE_ACCOUNT = "ifrs-full_CashAndCashEquivalents"
REQUIRED_INTEREST_SOURCE_ACCOUNT = "ifrs-full_InterestExpense"
# POLICY8 item 2 (owner + Codex): Korean issuers declare dividends per fiscal
# year, so a NULL quarterly dps (Q1-Q3 and standalone Q4, is_annual false) is
# structurally not applicable.  Such cells are counted as ``not_applicable``,
# outside cells_total and NULL.  Annual dps stays in scope.  A company whose
# financial_data has a positive quarterly (Q1-Q3, is_annual false) dps in
# 2022-2026 is treated as a quarterly payer and all its quarterly dps cells stay
# in scope.  Zero is not evidence: 140 companies carry 0.0 placeholders
# (incl. known quarterly payers such as 000660), so it cannot separate payers.
NOT_APPLICABLE_QUARTERLY_FIELDS = frozenset({"dps"})
QUARTERLY_PAYER_YEARS = range(2022, 2027)
COUNT_KEYS = ("cells_total", "verified", "differ", "unverifiable", "NULL")
VIA_KEYS = ("verified_via_restated", "verified_via_first_reported", "verified_via_fnguide_override")

# ``share_history`` is reused for every displayed cell in a coverage run.  The
# old per-cell filter/sort made large runs quadratic in the number of history
# rows and could be interrupted before producing the diff CSV.
_SHARE_HISTORY_INDEX_CACHE = {}


def _share_history_index(share_history):
    cache_key = id(share_history)
    cached = _SHARE_HISTORY_INDEX_CACHE.get(cache_key)
    # keep a reference to the list so its id cannot be reused by another list
    if cached is not None and cached[2] is share_history and cached[0] == len(share_history):
        return cached[1]
    index = {}
    for item in share_history:
        index.setdefault(str(item.get("stock_code")), []).append(item)
    for items in index.values():
        items.sort(key=lambda h: str(h.get("effective_from") or ""))
    _SHARE_HISTORY_INDEX_CACHE[cache_key] = (len(share_history), index, share_history)
    return index


def _snapshot_field_is_comparable(field, raw_data):
    """Accept snapshot scalars only when their row/account identity is explicit."""
    if field != "cash":
        return True
    if not isinstance(raw_data, dict):
        return False
    provenance = raw_data.get("_provenance") or {}
    return provenance.get("source_account_id") == REQUIRED_CASH_SOURCE_ACCOUNT


def _interest_source_is_comparable(account_id, account_nm, fnguide_row_key=None):
    """Require both PG account identity and persisted FnGuide row identity."""
    return (account_id == REQUIRED_INTEREST_SOURCE_ACCOUNT and
            str(account_nm or "").replace(" ", "") == "이자비용" and
            bool(fnguide_row_key))


def _precision_unit(value):
    """Return the coarsest decimal unit visible in a rounded PG integer."""
    try:
        value = abs(float(value))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value == 0:
        return None
    for unit in (10**12, 10**11, 10**10, 10**9, 10**8):
        if math.isclose(value / unit, round(value / unit), rel_tol=0, abs_tol=1e-9):
            return unit
    return None


def _float32(value):
    return struct.unpack("f", struct.pack("f", float(value)))[0]


def _values_match(field, display_value, source_value):
    """Apply the field's stored-unit comparison policy."""
    if field in FLOAT4_FIELDS:
        # PostgreSQL stores these financial_data columns as float4 and FnGuide
        # publishes rounded won amounts.  Compare in the stored unit after the
        # float32 conversion, using the same KRW tolerance as other monetary
        # fields; exact float32 equality rejects ordinary source rounding.
        return abs(_float32(display_value) - _float32(source_value)) <= TOLERANCE
    if field in PER_SHARE_FIELDS:
        # EPS/BPS are won per share, never the monetary 2,000,000-won tolerance.
        return math.isclose(float(display_value), float(source_value), rel_tol=1e-6, abs_tol=1e-6)
    return abs(float(display_value) - float(source_value)) <= TOLERANCE


def _period_end(row):
    year, quarter = int(row["year"]), int(row.get("quarter") or 0)
    if quarter == 0 or bool(row.get("is_annual", False)):
        return date(year, 12, 31)
    month = quarter * 3
    return date(year, month, calendar.monthrange(year, month)[1])


def _as_date(value):
    try:
        raw = str(value)[:10] if value else ""
        if len(raw) == 8 and raw.isdigit():
            return date(int(raw[:4]), int(raw[4:6]), int(raw[6:]))
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def _per_share_comparable(row, source_row, share_history=()):
    """Require coverage at both dates and no recorded share change between them."""
    period_end = _period_end(row)
    history = _share_history_index(share_history).get(str(row.get("stock_code")), ())
    snapshot = _as_date(source_row.get("snapshot_date"))
    if not period_end or not snapshot or snapshot < period_end:
        return False
    # A share event after the stored FnGuide snapshot cannot be used to infer
    # what basis that snapshot used; the evidence window is therefore unknown.
    if any((start := _as_date(item.get("effective_from"))) is not None and start > snapshot for item in history):
        return False
    def covering(day):
        for item in history:
            start, end = _as_date(item.get("effective_from")), _as_date(item.get("effective_to"))
            if start and start <= day and (end is None or day <= end):
                return item
        return None
    before, after = covering(period_end), covering(snapshot)
    if not before or not after or before.get("shares_issued") is None or after.get("shares_issued") is None:
        return False
    return not any(
        (start := _as_date(item.get("effective_from"))) is not None and period_end < start <= snapshot
        for item in history
    )


def classify_differ(row, source_row=None, exception_keys=()):
    """Classify a non-null mismatch before it contributes to ``differ``."""
    key = (row.get("stock_code", row.get("code", row.get("ticker"))), row.get("year"), row.get("quarter", 0), row.get("report_type", "CFS"), row.get("field"))
    if key in set(exception_keys) or (_identity(row), row.get("field")) in set(exception_keys):
        return "registered exception"
    if row.get("report_type", "CFS").upper() == "OFS":
        if not source_row or str(source_row.get("basis") or source_row.get("report_type") or "").upper() != "OFS":
            return "basis"
    if row.get("field") in PER_SHARE_FIELDS:
        return "real"
    unit = _precision_unit(row.get("value"))
    if unit and abs(float(row["value"]) - float(source_row["value"])) < unit:
        return "precision"
    return "real"

def _identity(row):
    code = row.get("stock_code", row.get("code", row.get("ticker")))
    period = str(row.get("period") or "")
    year = int(row["year"]) if row.get("year") is not None else (int(period[:4]) if period[:4].isdigit() else None)
    quarter = int(row.get("quarter") or (period.split("Q", 1)[1] if "Q" in period else 0))
    annual = bool(row.get("is_annual", quarter == 0))
    # The financial-table API treats annual quarter 0/4 copies as one year.
    # Keep real quarterly Q4 (is_annual=false) separate from annual Q4.
    if annual:
        quarter = 0
    report_type = str(row.get("report_type") or "CFS").upper()
    basis = str(row.get("basis") or row.get("ui_basis") or report_type).upper()
    return (code, year, quarter, annual, report_type, basis)

def _dedupe_display(rows):
    """Dedupe like routes/dart_excel.py:1233-1263 (one annual row/year/basis)."""
    def preference(row):
        source = str(row.get("data_source") or "").lower()
        report_type = str(row.get("report_type") or "CFS").upper()
        quarter = int(row.get("quarter") or 0)
        return (
            0 if source == "fnguide" and report_type == "CFS" else
            1 if "dart" in source and report_type == "CFS" and quarter == 4 else
            2 if report_type == "CFS" else 3,
            -int(row.get("id") or 0),
        )
    chosen = {}
    for row in rows:
        key = (_identity(row), row.get("field"))
        if key not in chosen or preference(row) < preference(chosen[key]):
            chosen[key] = row
    return list(chosen.values())

def _period(row):
    if row.get("period") is not None:
        return row["period"]
    return f"{row['year']}A" if row.get("is_annual", not row.get("quarter")) else f"{row['year']}Q{row['quarter']}"

def _is_quarterly_cell(row):
    """True for Q1-Q4 cells that are not annual copies (API period != 'YYYYA')."""
    _code, _year, quarter, annual, _rt, _basis = _identity(row)
    return not annual and 1 <= quarter <= 4


def quarterly_payers(rows, fields=NOT_APPLICABLE_QUARTERLY_FIELDS):
    """Return {(stock_code, field)} with a positive Q1-Q3 value in 2022-2026."""
    payers = set()
    for row in rows:
        field = row.get("field")
        if field not in fields:
            continue
        code, year, quarter, annual, _rt, _basis = _identity(row)
        value = row.get("value")
        if annual or not 1 <= quarter <= 3 or year not in QUARTERLY_PAYER_YEARS or value is None:
            continue
        try:
            positive = float(value) > 0
        except (TypeError, ValueError):
            positive = False
        if positive:
            payers.add((code, field))
    return payers


def _source_index(source_rows):
    """Index every source row per key; the last row stays the primary (legacy)."""
    by_key, by_period = {}, {}
    for r in source_rows:
        by_key.setdefault((_identity(r), r["field"]), []).append(r)
        by_period.setdefault((r.get("stock_code", r.get("code", r.get("ticker"))), r.get("year"), r.get("quarter", 0), r["field"]), []).append(r)
    return by_key, by_period


def _candidates_for(row, by_key, by_period):
    cands = by_key.get((_identity(row), row.get("field")))
    # A consolidated source cannot verify a separate/OFS display row.
    if not cands and row.get("report_type", "CFS").upper() == "OFS":
        cands = by_period.get((row.get("stock_code", row.get("code")), row.get("year"), row.get("quarter", 0), row.get("field")))
    return cands or []


def _comparable(row, source_row, share_history):
    if source_row is None or source_row.get("value") is None:
        return False
    if row.get("field") in PER_SHARE_FIELDS and not _per_share_comparable(row, source_row, share_history):
        return False
    if row.get("report_type", "CFS").upper() == "OFS" and str(source_row.get("basis", source_row.get("report_type", ""))).upper() != "OFS":
        return False
    return True


def match_cell(row, candidates, share_history=()):
    """Return (status, primary_source, via) for a non-null display cell.

    status: 'unverifiable' | 'verified' | 'differ'.  The primary source is the
    last candidate (unchanged legacy precedence: DART raw rows come last).  via
    names the rule that verified a cell when the primary value itself did not:
    'restated:<kind>' = a policy-allowed DART alternative (next-year restated
    column), 'fnguide_override' = FnGuide wcomp equals the DB while the DART
    reference differs.  Nothing is merged silently: every via is counted.
    """
    primary = candidates[-1] if candidates else None
    if not _comparable(row, primary, share_history):
        return "unverifiable", primary, None
    field, value = row.get("field"), row.get("value")
    if _values_match(field, value, primary.get("value")):
        return "verified", primary, None
    if primary.get("source") == "dart_raw":
        alternatives = primary.get("alternatives") or ()
        # Restated (policy-allowed) alternatives win over legacy first-reported ones.
        for kind, alt in sorted(alternatives, key=lambda a: not str(a[0]).startswith("restated")):
            if alt is not None and _values_match(field, value, alt):
                group = "restated" if str(kind).startswith("restated") else "first_reported"
                return "verified", primary, f"{group}:{kind}"
        for other in candidates[:-1]:
            if other.get("source") != "dart_raw" and _comparable(row, other, share_history) and _values_match(field, value, other.get("value")):
                return "verified", primary, "fnguide_override"
    return "differ", primary, None


def load_unverifiable_dart_013(path):
    """Load exact displayed-cell identities classified as DART status 013."""
    if not path:
        return set()
    keys = set()
    try:
        with Path(path).open(newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                if row.get("field") and row.get("stock_code"):
                    if "is_annual" in row:
                        row["is_annual"] = str(row["is_annual"]).strip().lower() in {"1", "true", "t", "yes"}
                    keys.add((_identity(row), row["field"]))
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ValueError(f"unable to read unverifiable DART 013 CSV: {path}: {exc}") from exc
    if not keys:
        raise ValueError(f"unverifiable DART 013 CSV has no valid rows: {path}")
    return keys


def displayed_field_coverage(rows, source_rows, fields=DISPLAYED_FIELDS, exception_keys=(), share_history=(), unverifiable_dart_013_keys=()):
    """Classify each deduped display cell against FnGuide by the same key."""
    display = _dedupe_display([r for r in rows if r.get("field") in fields])
    payers = quarterly_payers(rows)  # any DB row, before API dedupe
    by_key, by_period = _source_index(source_rows)
    unverifiable_dart_013_keys = set(unverifiable_dart_013_keys)
    aggregate = {}
    for row in display:
        field, period, value = row["field"], _period(row), row.get("value")
        item = aggregate.setdefault((field, period), {"field": field, "period": period, "cells_total": 0, "verified": 0, "differ": 0, "unverifiable": 0, "unverifiable_dart_013": 0, "NULL": 0, "not_applicable": 0, "verified_via_restated": 0, "verified_via_first_reported": 0, "verified_via_fnguide_override": 0})
        if (value is None and field in NOT_APPLICABLE_QUARTERLY_FIELDS and _is_quarterly_cell(row)
                and (_identity(row)[0], field) not in payers):
            item["not_applicable"] += 1
            continue
        item["cells_total"] += 1
        if value is None:
            item["NULL"] += 1
            continue
        status, source_row, via = match_cell(row, _candidates_for(row, by_key, by_period), share_history)
        if status == "unverifiable" and (_identity(row), field) in unverifiable_dart_013_keys:
            item["unverifiable_dart_013"] += 1
        else:
            item[status] += 1
        if via == "fnguide_override":
            item["verified_via_fnguide_override"] += 1
        elif via:
            item["verified_via_restated" if via.startswith("restated:") else "verified_via_first_reported"] += 1
            item.setdefault("alternative_kind_counts", {}).setdefault(via, 0)
            item["alternative_kind_counts"][via] += 1
        if status == "differ":
            cls = classify_differ(row, source_row, exception_keys)
            item.setdefault("class_counts", {}).setdefault(cls, 0)
            item["class_counts"][cls] += 1
    return list(aggregate.values())


def classify_all_diff_cells(rows, source_rows, exception_keys=(), share_history=()):
    """Return one auditable record for every candidate mismatch."""
    by_key, by_period = _source_index(source_rows)
    out = []
    for row in _dedupe_display(rows):
        if row.get("value") is None:
            continue
        status, src, _via = match_cell(row, _candidates_for(row, by_key, by_period), share_history)
        if status != "differ":
            continue
        out.append({"stock_code": row.get("stock_code", row.get("code")), "year": row.get("year"), "quarter": row.get("quarter", 0), "field": row.get("field"), "report_type": row.get("report_type", "CFS"), "pg_value": row.get("value"), "fnguide_value": src.get("value"), "classification": classify_differ(row, src, exception_keys)})
    return out

def summarize_coverage(rows):
    fields = {}
    for row in rows:
        item = fields.setdefault(row["field"], {"field": row["field"], "cells_total": 0, "verified": 0, "differ": 0, "unverifiable": 0, "unverifiable_dart_013": 0, "NULL": 0, "not_applicable": 0, **{k: 0 for k in VIA_KEYS}})
        for key in COUNT_KEYS: item[key] += row[key]
        item["not_applicable"] += row.get("not_applicable", 0)
        item["unverifiable_dart_013"] += row.get("unverifiable_dart_013", 0)
        # verified_via_* are subsets of verified, reported so nothing is hidden.
        for key in VIA_KEYS: item[key] += row.get(key, 0)
    totals = {key: sum(item[key] for item in fields.values()) for key in (*COUNT_KEYS, "not_applicable", "unverifiable_dart_013", *VIA_KEYS)}
    alt_kinds = {}
    for row in rows:
        for kind, n in (row.get("alternative_kind_counts") or {}).items():
            alt_kinds[kind] = alt_kinds.get(kind, 0) + n
    totals["verified_via_alternative_by_kind"] = dict(sorted(alt_kinds.items()))
    totals["verified_primary_reference"] = totals["verified"] - sum(totals[k] for k in VIA_KEYS)
    # Strict reading: legacy first-reported matches where policy wants restated are not counted.
    totals["coverage_pct_policy_strict"] = round(100 * (totals["verified"] - totals["verified_via_first_reported"]) / totals["cells_total"], 4) if totals["cells_total"] else 0.0
    assert totals["cells_total"] == totals["verified"] + totals["differ"] + totals["unverifiable"] + totals["NULL"] + totals["unverifiable_dart_013"]
    for item in fields.values(): assert item["cells_total"] == sum(item[k] for k in ("verified", "differ", "unverifiable", "NULL", "unverifiable_dart_013"))
    totals["coverage_pct"] = round(100 * totals["verified"] / totals["cells_total"], 4) if totals["cells_total"] else 0.0
    return {"fields": list(fields.values()), "periods": rows, "overall": totals, "scope": "financial-table API displayed fields, 2022-2026; API-deduped annual/Q1-Q4 rows; NULLs included; verified includes verified_via_restated (DB equals a policy-allowed next-year restated DART column), verified_via_first_reported (DB equals the first-reported filing where the policy asks for restated; coverage_pct_policy_strict excludes these) and verified_via_fnguide_override (FnGuide wcomp equals DB while the DART reference differs), both counted explicitly; quarterly dps NULL cells of non-quarterly-payers reported as not_applicable outside cells_total (POLICY8-2)"}

def fold_dart_extended_coverage(report, dart_report, fields=DART_EXTENDED_FIELDS,
                                primary_unverifiable=(), primary_013=()):
    """Fold extended DART results only into cells unresolved by the primary pass."""
    import copy
    folded = copy.deepcopy(report)
    primary_only = copy.deepcopy(report)
    eligible = set(primary_unverifiable) | set(primary_013)
    dart_cells = dart_report.get("cells", [])
    folded_fields = set()
    for field in fields:
        target = next((row for row in folded["fields"] if row["field"] == field), None)
        if target is None:
            continue
        moved = {"verified": 0, "differ": 0}
        seen = set()
        for cell in dart_cells:
            if cell.get("field") != field:
                continue
            key = (_identity({"stock_code": cell["stock_code"], "year": cell["year"],
                              "quarter": cell["quarter"], "is_annual": int(cell["quarter"]) == 0,
                              "report_type": cell["report_type"], "basis": cell["report_type"]}), field)
            if key in eligible and key not in seen:
                seen.add(key)
                moved["verified" if cell.get("cause_class", "").startswith("within_2m") else "differ"] += 1
        amount = moved["verified"] + moved["differ"]
        target["verified"] += moved["verified"]
        target["differ"] += moved["differ"]
        target["unverifiable"] -= moved["verified"]
        target["unverifiable"] -= moved["differ"]
        target["unverifiable_dart_013"] = max(0, target.get("unverifiable_dart_013", 0) - min(target.get("unverifiable_dart_013", 0), moved["verified"] + moved["differ"]))
        target["verified_via_dart_extended"] = moved["verified"]
        target["dart_extended_differ"] = moved["differ"]
        target["cells_total"] = (target["verified"] + target["differ"] + target["unverifiable"]
                                  + target.get("NULL", 0) + target.get("not_applicable", 0)
                                  + target.get("unverifiable_dart_013", 0))
        if amount:
            folded_fields.add(field)
    overall = folded["overall"]
    for key in ("verified", "differ", "unverifiable", "NULL", "not_applicable", "unverifiable_dart_013", "cells_total"):
        overall[key] = sum(row.get(key, 0) for row in folded["fields"])
    overall["coverage_pct"] = round(100 * overall["verified"] / overall["cells_total"], 4) if overall["cells_total"] else 0.0
    folded["coverage_pct_primary_only"] = primary_only["overall"].get("coverage_pct", 0.0)
    folded["primary_only"] = primary_only
    folded["dart_extended_folded_fields"] = sorted(folded_fields)
    return folded

BALANCE_FIELDS = frozenset({"total_assets", "total_liabilities", "total_equity"})
# docs/RESTATED_CONSISTENCY_POLICY_20261028.md: fiscal years up to 2022 use the
# restated basis for annual and Q1-Q3 (user_policy_20261027_restated_consistency);
# 2023+ keeps Q1-Q3 as first reported (thstrm), annual restated, Q4 flow =
# annual - Q3 cumulative (D-6) (user_policy_20261028_fnguide_convention).
# Q4 balance = annual (FINANCIAL_STATEMENTS.md section 2-1), i.e. restated annual.
RESTATED_QUARTER_LAST_YEAR = 2022


def dart_reference_values(read, exists, code, year, quarter, annual, basis, field):
    """Return (policy_value, policy_kind, [(alternative_kind, value), ...]).

    ``read(code, fiscal_year, fiscal_quarter, basis, field, column)`` reads a
    retained DART filing (fiscal key; quarter 0 = annual report) and
    ``exists(code, fiscal_year, fiscal_quarter, basis)`` says whether it is
    retained.  Restated values come only from the next fiscal year's filing.
    Alternatives are values accepted besides the policy value, each counted
    under its own kind, never silently merged:
    ``restated_*`` = next-year restated comparative columns (policy-allowed);
    ``first_reported_*`` = the period's own first-reported filing where the
    policy asks for the restated value (legacy D-6 as applied; the DB has not
    been realigned to the restated basis for these cells).
    """
    year, quarter = int(year), int(quarter)
    nxt = year + 1

    def restated(q, column):
        return read(code, nxt, q, basis, field, column) if exists(code, nxt, q, basis) else None

    def latest_annual():
        value = restated(0, "frmtrm_amount")
        if value is not None:
            return value, "restated_annual"
        return read(code, year, 0, basis, field), "first_reported_annual"

    alternatives = []

    def add_alt(kind, value, policy_value):
        if value is not None and value != policy_value and all(v != value for _k, v in alternatives):
            alternatives.append((kind, value))

    if annual:
        if field == "eps":
            # Annual EPS is anchored to the fiscal year's own as-filed report.
            # A next-year comparative is a restatement, not the annual EPS
            # reference; missing/ambiguous as-filed lines remain unverifiable.
            value = read(code, year, 0, basis, field)
            return value, "as_filed_annual" if value is not None else None, alternatives
        value, kind = latest_annual()
        return value, kind, alternatives
    if quarter == 4 and field in BALANCE_FIELDS:
        value, kind = latest_annual()
        # A later quarterly report's prior-year-end column is the same balance,
        # restated (178920 2024: 2025 Q2/Q3 frmtrm 335.80bn, 2025 annual frmtrm 335.16bn).
        for q in (3, 2, 1):
            add_alt(f"restated_year_end_next_q{q}", restated(q, "frmtrm_amount"), value)
        if kind == "restated_annual":
            add_alt("first_reported_annual", read(code, year, 0, basis, field), value)
        return value, f"q4_balance={kind}", alternatives
    if quarter == 4:
        annual_value, annual_kind = latest_annual()
        annual_first = read(code, year, 0, basis, field) if annual_kind == "restated_annual" else annual_value
        ytd3_first = read(code, year, 3, basis, field, "thstrm_add_amount")
        ytd3_restated = restated(3, "frmtrm_add_amount")
        if annual_value is None:
            return None, None, alternatives

        def legacy(value):
            # Legacy D-6 as applied: first-reported annual - first-reported Q3 cumulative.
            if annual_first is not None and ytd3_first is not None:
                add_alt("first_reported_annual_minus_first_reported_ytd3", annual_first - ytd3_first, value)

        if year <= RESTATED_QUARTER_LAST_YEAR and ytd3_restated is not None:
            value = annual_value - ytd3_restated
            if ytd3_first is not None:
                add_alt("first_reported_ytd3", annual_value - ytd3_first, value)
            legacy(value)
            return value, f"q4_flow={annual_kind}-restated_ytd3", alternatives
        if ytd3_first is None:
            return None, None, alternatives
        value = annual_value - ytd3_first
        if ytd3_restated is not None:
            add_alt("restated_ytd3", annual_value - ytd3_restated, value)
        legacy(value)
        return value, f"q4_flow={annual_kind}-first_reported_ytd3", alternatives
    first = read(code, year, quarter, basis, field)
    if field in BALANCE_FIELDS:
        # A quarter-end balance is never restated in a later filing's columns
        # (quarterly frmtrm_amount is the prior year-end), so only thstrm exists.
        return first, "first_reported_balance", alternatives
    restated_3m = restated(quarter, "frmtrm_q_amount")
    if first is None:
        # No retained first-reported value for the period itself: unverifiable
        # (a next-year comparative may describe a different reporting entity,
        # e.g. 309710 2025 Q1 has no CFS filing but 2026 Q1 CFS comparatives).
        return None, None, alternatives
    if year <= RESTATED_QUARTER_LAST_YEAR and restated_3m is not None:
        add_alt("first_reported_q3m", first, restated_3m)
        return restated_3m, "restated_q3m", alternatives
    add_alt("restated_q3m", restated_3m, first)
    return first, "first_reported_q3m", alternatives


def dart_confirmed_coverage(rows, source_rows, raw_root=None, fields=DART_CONFIRMED_FIELDS):
    """Return a separately labelled tier based on retained same-basis DART raw."""
    import fin_norm
    root = Path(raw_root) if raw_root else fin_norm.RAW_DART
    fnguide = {(_identity(r), r["field"]) for r in source_rows
               if r.get("value") is not None and r.get("source") != "dart_raw"}

    @lru_cache(maxsize=256)
    def parsed_dart_payload(path):
        payload = Path(path).read_bytes()
        try:
            payload = __import__("gzip").decompress(payload)
        except OSError:
            pass
        return json.loads(payload)

    def read(code, year, quarter, basis, field, column="thstrm_amount"):
        old = fin_norm.RAW_DART
        try:
            fin_norm.RAW_DART = root
            if field in DART_EXTENDED_FIELDS:
                from scripts.review.owner_raw_check import line_value
                path = fin_norm.dart_raw_path(code, year, quarter, basis)
                if not path.exists():
                    return None
                return line_value(parsed_dart_payload(str(path)), field, basis, column)
            return fin_norm.raw(code, year, quarter, basis, field, column)
        except (AttributeError, TypeError, ValueError, OSError, json.JSONDecodeError):
            return None
        finally:
            fin_norm.RAW_DART = old

    def exists(code, year, quarter, basis):
        by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), int(quarter))
        return (root / str(code) / f"{by}_{bq}_{basis}.json.gz").exists()

    def dart_display_value(code, year, quarter, annual, basis, field):
        """Policy DART reference value (kept for callers/tests)."""
        return dart_reference_values(read, exists, code, year, quarter, annual, basis, field)[0]

    counts = {f: {"dart_confirmed": 0, "dart_differ": 0, "without_any_source": 0,
                  "raw_file_missing": 0, "account_missing": 0, "q3_file_missing": 0,
                  "dart_confirmed_via_alternative": 0} for f in fields}
    alternative_totals = {}
    reason_totals = {"raw_file_missing": 0, "account_missing": 0, "q3_file_missing": 0, "fx_not_krw": 0}
    cells = []
    for row in _dedupe_display([r for r in rows if r.get("field") in fields]):
        key = (_identity(row), row["field"])
        if row.get("value") is None or key in fnguide:
            continue
        code, year, quarter, annual, _report_type, basis = _identity(row)
        if basis not in ("CFS", "OFS"):
            continue
        by, bq = fin_norm.dart_key_for_fiscal(str(code), int(year), 0 if annual else int(quarter))
        annual_path = root / str(code) / f"{by}_0_{basis}.json.gz"
        read_quarter = 0 if int(quarter) == 4 and row["field"] in {"total_assets", "total_liabilities", "total_equity", "cash"} else (3 if int(quarter) == 4 else bq)
        q_path = root / str(code) / f"{by}_{read_quarter}_{basis}.json.gz"
        dart_value, policy_kind, alternatives = dart_reference_values(
            read, exists, str(code), int(year), int(quarter), annual, basis, row["field"])
        if not annual_path.exists() and not q_path.exists():
            counts[row["field"]]["without_any_source"] += 1
            counts[row["field"]]["raw_file_missing"] += 1
            reason_totals["raw_file_missing"] += 1
            continue
        if int(quarter) == 4 and row["field"] not in {"total_assets", "total_liabilities", "total_equity"} and annual_path.exists() and not q_path.exists():
            counts[row["field"]]["without_any_source"] += 1
            counts[row["field"]]["q3_file_missing"] += 1
            reason_totals["q3_file_missing"] += 1
            continue
        currency_reader = getattr(fin_norm, "raw_currency", None)
        try:
            currency = (currency_reader(str(code), int(year), 0 if annual else int(quarter), basis)
                        if currency_reader else None)
        except (AttributeError, KeyError, TypeError, ValueError, OSError, json.JSONDecodeError):
            currency = None
        if currency and currency.upper() != "KRW":
            counts[row["field"]]["without_any_source"] += 1
            reason_totals["fx_not_krw"] += 1
            continue
        if dart_value is None:
            counts[row["field"]]["without_any_source"] += 1
            counts[row["field"]]["account_missing"] += 1
            reason_totals["account_missing"] += 1
            continue
        pg32, dart32 = float32(row["value"]), float32(dart_value)
        delta = abs(pg32 - dart32)
        tol = 0.0 if row["field"] == "eps" else (1.0 if row["field"] in PER_SHARE_FIELDS else TOLERANCE)
        confirmed = delta <= tol
        via = None
        if not confirmed:
            via = next((kind for kind, value in alternatives
                        if abs(pg32 - float32(value)) <= tol), None)
        item = {"stock_code": code, "year": year, "quarter": quarter, "report_type": basis,
                "field": row["field"], "pg_value": row["value"], "dart_value": dart_value,
                "dart_policy_kind": policy_kind, "dart_alternatives": alternatives,
                "pg_float32": pg32, "dart_float32": dart32, "delta_float32": delta,
                "cause_class": ("within_2m_float32" if confirmed else
                                f"within_2m_float32_alternative:{via}" if via else "real_difference")}
        cells.append(item)
        counts[row["field"]]["dart_confirmed" if confirmed or via else "dart_differ"] += 1
        if via:
            counts[row["field"]]["dart_confirmed_via_alternative"] += 1
            alternative_totals[via] = alternative_totals.get(via, 0) + 1
    total = {name: sum(values[name] for values in counts.values())
             for name in ("dart_confirmed", "dart_differ", "without_any_source")}
    # dart_confirmed includes cells matching a policy-allowed alternative
    # (restated next-year comparative column); reported separately here.
    return {"fields": counts, "cells": cells, "total": total,
            "dart_confirmed_via_alternative": dict(sorted(alternative_totals.items())),
            "unverifiable_reasons": reason_totals, "tier": "dart_confirmed"}


def dart_source_rows(rows, source_rows, raw_root=None, fields=DART_CONFIRMED_FIELDS):
    """Expose every retained same-basis DART value, independent of match."""
    # This source tier is independent of FnGuide matching: emit the DART value
    # for every retained same-basis display row, including rows already present
    # in source_rows.
    tier = dart_confirmed_coverage(rows, [], raw_root=raw_root, fields=fields)
    return [{"stock_code": x["stock_code"], "year": x["year"], "quarter": x["quarter"],
             "is_annual": int(x["quarter"]) == 0, "report_type": x["report_type"],
             "basis": x["report_type"], "field": x["field"], "value": x["dart_value"],
             "source": "dart_raw", "policy_kind": x.get("dart_policy_kind"),
             "alternatives": list(x.get("dart_alternatives") or ())}
            for x in tier["cells"]
            ]


def worst_unresolved(rows, source_rows, limit=15):
    """Rank field/period cells by unverifiable plus NULL, with an actionable reason."""
    source_fields = {r.get("field") for r in source_rows if r.get("value") is not None}
    ranked = sorted((r for r in rows if r.get("unverifiable", 0) + r.get("NULL", 0)),
                    key=lambda r: (-r["unverifiable"] - r["NULL"], r["field"], r["period"]))
    return [{**r, "unresolved": r["unverifiable"] + r["NULL"],
             "unverifiable_reason": "no FnGuide field at all" if r["field"] not in source_fields else "missing for that period"}
            for r in ranked[:limit]]

def rows_from_connection(conn):
    available = {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='financial_data'").fetchall()}
    columns = [f for f in DISPLAYED_FIELDS if f in available]
    rows = []
    for record in conn.execute(f"SELECT stock_code, year, quarter, is_annual, report_type, id, {','.join(columns)} FROM financial_data WHERE year BETWEEN 2022 AND 2026").fetchall():
        code, year, quarter, annual, report_type, row_id = record[:6]
        for field, value in zip(columns, record[6:]):
            rows.append({"stock_code": code, "year": year, "quarter": quarter, "is_annual": annual, "report_type": report_type or "CFS", "basis": report_type or "CFS", "id": row_id, "field": field, "value": value})
    source_rows = []
    for code, year, quarter, report_type, field, _db, value in conn.execute("""SELECT stock_code, year, quarter, report_type, field, db_value, fnguide_value FROM financial_field_verification WHERE year BETWEEN 2022 AND 2026 AND fnguide_source = 'fnguide_wcomp_raw' AND fnguide_value IS NOT NULL""").fetchall():
        source_rows.append({"stock_code": code, "year": year, "quarter": quarter, "is_annual": int(quarter) == 0, "report_type": report_type, "basis": report_type, "field": field, "value": value})
    source_columns = [f for f in DISPLAYED_FIELDS if f in {"eps", "bps", "cash"}]
    raw_snapshot_fields = {"gross_profit", "cost_of_sales", "pretax_income", "tax_expense"}
    if source_columns:
        snapshot_sources = []
        for record in conn.execute(f"SELECT stock_code, year, quarter, is_annual, report_type, {','.join(source_columns)}, raw_data_json, fetched_at FROM financial_source_snapshot WHERE year BETWEEN 2022 AND 2026 AND data_source = 'fnguide'").fetchall():
            code, year, quarter, annual, report_type = record[:5]
            raw_data = record[5 + len(source_columns)]
            snapshot_date = record[6 + len(source_columns)]
            if isinstance(raw_data, str):
                try:
                    raw_data = json.loads(raw_data)
                except json.JSONDecodeError:
                    raw_data = None
            for field, value in zip(source_columns, record[5:]):
                if value is not None and _snapshot_field_is_comparable(field, raw_data):
                    snapshot_sources.append({"stock_code": code, "year": year, "quarter": quarter, "is_annual": annual, "report_type": report_type or "CFS", "basis": report_type or "CFS", "field": field, "value": value, "snapshot_date": snapshot_date})
            for field in raw_snapshot_fields:
                value = raw_data.get(field) if isinstance(raw_data, dict) else None
                if value is not None:
                    snapshot_sources.append({"stock_code": code, "year": year, "quarter": quarter, "is_annual": annual, "report_type": report_type or "CFS", "basis": report_type or "CFS", "field": field, "value": value, "snapshot_date": snapshot_date})
        source_rows.extend(snapshot_sources)
        # FnGuide stores income-statement Q4 as annual less Q3 cumulative.
        for annual in snapshot_sources:
            if annual["quarter"] != 0 or annual["field"] not in {"gross_profit", "cost_of_sales", "pretax_income", "tax_expense"}:
                continue
            q3 = next((row for row in snapshot_sources if row["stock_code"] == annual["stock_code"] and row["year"] == annual["year"] and row["quarter"] == 3 and row["field"] == annual["field"] and row["report_type"] == annual["report_type"]), None)
            if q3 is not None:
                source_rows.append({**annual, "quarter": 4, "is_annual": False, "value": _float32(annual["value"]) - _float32(q3["value"])})
    # FnGuide-backed extra-account rows are annual-only and carry no quarter.
    # financial_extra_accounts does not persist the FnGuide row key, so an
    # aggregate/definition match cannot be proved for this field today.
    for code, year, report_type, value, account_id, account_nm in conn.execute("SELECT stock_code, fiscal_year, report_type, fnguide_krw, account_id, account_nm FROM financial_extra_accounts WHERE field = 'interest_expense' AND fiscal_year BETWEEN 2022 AND 2026 AND fnguide_krw IS NOT NULL AND account_id = %s", (REQUIRED_INTEREST_SOURCE_ACCOUNT,)).fetchall():
        if _interest_source_is_comparable(account_id, account_nm):
            source_rows.append({"stock_code": code, "year": year, "quarter": 0, "is_annual": True, "report_type": report_type or "CFS", "basis": report_type or "CFS", "field": "interest_expense", "value": value})
    share_history = [dict(r) for r in conn.execute("SELECT stock_code, effective_from, effective_to, shares_issued FROM security_share_history WHERE shares_issued > 0").fetchall()]
    # Raw-DART parsing is local Python work and can outlast the database's
    # idle-in-transaction timeout.  End the read-only SQL transaction before
    # entering that phase; lightweight test doubles may omit rollback().
    rollback = getattr(conn, "rollback", None)
    if rollback is not None:
        rollback()
    source_rows.extend(dart_source_rows(rows, source_rows))
    return rows, source_rows, share_history
