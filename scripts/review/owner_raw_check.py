#!/usr/bin/env python3
"""Independent raw-DART verifier for owner apply CSVs (read-only, no DB writes).

Each owner row (stock_code, year, quarter, is_annual, report_type CFS/OFS, field,
after|new_value) is recomputed straight from the gzip JSON DART files and compared.

Independence: the value is NOT taken from fin_norm.raw / financial_rereview extract.
fin_norm is imported only for account-id priority lists
(preferred_financial_account_ids) and the fiscal key map (dart_key_for_fiscal);
both can be replaced (tests, --fiscal-map, --assume-december).

Policy (docs/FINANCIAL_STATEMENTS.md):
  * Q1-Q3 flow  = that report's 3-month thstrm_amount
  * Q4 flow     = annual thstrm_amount - Q3 report thstrm_add_amount (same concept)
  * balances    = thstrm_amount of the period's own report; Q4 from the annual report
  * quarter 0 / is_annual rows = annual report thstrm_amount
  * CFS net_income = parent-attributable line, else ProfitLoss (never comprehensive income)
  * CFS total_equity = parent-attributable equity
  * --restated (2022 mode): year Y from year Y+1 reports' prior-period columns:
      annual -> frmtrm_amount; Q1-Q3 flow -> frmtrm_q_amount;
      Q4 flow -> annual frmtrm_amount - Q3 frmtrm_add_amount; Q4 balance -> annual frmtrm_amount;
      Q1-Q3 balances are not available as restated (status no_line, how=restated_balance_unavailable).

File search order: the raw root, then each staging dir (configurable). Annual files may be
named {y}_0_{fs} or {y}_4_{fs}. A file whose reprt_code contradicts its slot is skipped.

Statuses: match / sign_only / mismatch / no_file / no_line. Exit 1 on any mismatch.

Usage:
  venv/bin/python scripts/review/owner_raw_check.py LIST.csv [...] [--restated]
      [--out result.csv] [--raw-root DIR] [--staging-glob GLOB | --no-staging]
      [--fiscal-map map.json | --assume-december] [--checked CSV ...] [--tol 1]
"""
from __future__ import annotations

import argparse
import csv
import glob
import gzip
import json
import math
import os
import re
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RAW_ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/data_raw/dart_fnltt")
DEFAULT_STAGING_GLOB = str(ROOT / "research_outputs" / "plan_20261120" / "*" / "staging")

FIELDS = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities",
          "total_equity", "gross_profit", "cost_of_sales", "pretax_income", "tax_expense",
          "interest_expense", "cash", "eps")
BALANCE_FIELDS = frozenset({"total_assets", "total_liabilities", "total_equity", "cash"})
REPRT = {0: "11011", 1: "11013", 2: "11012", 3: "11014"}
STATUSES = ("match", "sign_only", "mismatch", "no_file", "no_line")

# Fallback ids used only when fin_norm cannot be imported (e.g. isolated tests).
_FALLBACK_IDS = {
    "revenue": ("ifrs-full_Revenue", "dart_Revenue"),
    "operating_profit": ("dart_OperatingIncomeLoss", "ifrs-full_OperatingIncomeLoss"),
    "gross_profit": ("ifrs-full_GrossProfit", "ifrs_GrossProfit"),
    "cost_of_sales": ("ifrs-full_CostOfSales", "ifrs_CostOfSales"),
    "pretax_income": ("ifrs-full_ProfitLossBeforeTax", "ifrs_ProfitLossBeforeTax", "dart_ProfitLossBeforeTax"),
    "tax_expense": ("ifrs-full_IncomeTaxExpenseContinuingOperations", "ifrs-full_IncomeTaxExpenseBenefit",
                    "ifrs-full_IncomeTaxExpense", "dart_IncomeTaxExpense"),
    "interest_expense": ("ifrs-full_InterestExpense", "dart_InterestExpenseFinanceExpense", "dart_InterestExpense"),
}
NAMES = {
    "revenue": {"매출액", "수익(매출액)", "영업수익", "매출", "영업수익(매출액)", "매출액(영업수익)"},
    "operating_profit": {"영업이익", "영업이익(손실)", "영업손실"},
    "gross_profit": {"매출총이익", "매출총이익(손실)", "매출총손익"},
    "cost_of_sales": {"매출원가"},
    "pretax_income": {"법인세비용차감전순이익", "법인세비용차감전순이익(손실)", "법인세차감전순이익",
                      "법인세차감전순이익(손실)", "법인세비용차감전이익", "법인세비용차감전이익(손실)",
                      "법인세비용차감전순손실", "법인세비용차감전계속사업이익", "법인세비용차감전계속사업이익(손실)"},
    "tax_expense": {"법인세비용", "법인세비용(수익)", "법인세수익", "법인세수익(비용)", "법인세비용(이익)"},
    "interest_expense": {"이자비용"},
    "ni_total": {"당기순이익", "당기순이익(손실)", "당기순손실", "분기순이익", "분기순이익(손실)",
                 "반기순이익", "반기순이익(손실)", "분기순손실", "반기순손실"},
    "total_assets": {"자산총계"},
    "total_liabilities": {"부채총계"},
    "equity_total": {"자본총계"},
}
IS_SJ = ("IS", "CIS")
CASH_IDS = ("ifrs-full_CashAndCashEquivalents", "dart_CashAndDuefromBanks", "dart_CashAndCashEquivalents")
EPS_IDS = ("ifrs-full_BasicEarningsLossPerShare",)


@lru_cache(maxsize=None)
def _account_ids(field: str, fs: str) -> tuple:
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import fin_norm  # noqa: WPS433 - account-id lists only
        ids = fin_norm.preferred_financial_account_ids(field, fs)
        if ids:
            return tuple(ids)
    except Exception:  # pragma: no cover - fin_norm unavailable
        pass
    return _FALLBACK_IDS.get(field, ())


def num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = str(v).replace(",", "").strip()
    if not s or s == "-":
        return None
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    try:
        f = float(s)
    except ValueError:
        return None
    if not math.isfinite(f):
        return None
    return -f if neg else f


def _label(row) -> str:
    label = re.sub(r"\s", "", row.get("account_nm") or "")
    return re.sub(r"\((?:손실|이익)\)$", "", label)


_ACCOUNT_PREFIXES = frozenset(("ifrs", "ifrs-full", "dart"))


def _account_suffix(account_id) -> str:
    """Return the concept part of a supported DART/IFRS account id."""
    value = str(account_id or "")
    prefix, separator, suffix = value.partition("_")
    return suffix if separator and prefix in _ACCOUNT_PREFIXES else ""


def _account_id_matches(account_id, ids) -> bool:
    """Match only the same concept across supported taxonomy prefixes."""
    if account_id in ids:
        return True
    suffix = _account_suffix(account_id)
    return bool(suffix) and any(_account_suffix(expected) == suffix for expected in ids)


def is_loss_label(label: str) -> bool:
    lab = re.sub(r"\s", "", label or "")
    return bool(re.search(r"손실$", lab)) and "이익" not in lab and "손익" not in lab


def _is_continuing(row) -> bool:
    aid = str(row.get("account_id") or "").lower()
    lab = _label(row)
    return "continuing" in aid or "계속영업" in lab or "계속사업" in lab


def _first(rows, sjs, ids, col, names=None, prefer=None):
    """First non-empty value by id priority, then by label. Returns (value, row) or (None, None)."""
    pool = [r for r in rows if r.get("sj_div") in sjs]
    exact = [r for r in pool if _account_id_matches(r.get("account_id"), ids)]
    exact.sort(key=lambda r: next((i for i, expected in enumerate(ids)
                                   if _account_suffix(expected) == _account_suffix(r.get("account_id"))),
                                  len(ids)))
    if prefer:
        exact.sort(key=prefer)
    for r in exact:
        v = num(r.get(col))
        if v is not None:
            return v, r
    if names:
        normalized_names = {_label({"account_nm": name}) for name in names}
        named = [r for r in pool if _label(r) in normalized_names]
        if prefer:
            named.sort(key=prefer)
        for r in named:
            v = num(r.get(col))
            if v is not None:
                return v, r
    return None, None


def _loss_sign(v, row):
    if v is not None and v > 0 and row is not None and is_loss_label(row.get("account_nm") or ""):
        return -v
    return v


def _ni_total(rows, col):
    v, r = _first(rows, IS_SJ, ("ifrs-full_ProfitLoss",), col, NAMES["ni_total"])
    return _loss_sign(v, r)


def _ni_parent(rows, col):
    v, r = _first(rows, IS_SJ, ("ifrs-full_ProfitLossAttributableToOwnersOfParent",), col)
    if v is not None:
        return _loss_sign(v, r)
    # Label fallback: a '지배' attribution line after the ProfitLoss line and before any
    # comprehensive-income line of the same statement.
    for sj in IS_SJ:
        seq = [x for x in rows if x.get("sj_div") == sj]
        started = False
        for x in seq:
            aid = str(x.get("account_id") or "")
            lab = _label(x)
            if aid == "ifrs-full_ProfitLoss" or lab in NAMES["ni_total"]:
                started = True
                continue
            if not started:
                continue
            if "Comprehensive" in aid or "포괄" in lab:
                break
            if "지배" in lab and "비지배" not in lab:
                pv = num(x.get(col))
                if pv is not None:
                    return pv
    return None


def _tax(rows, col):
    ids = _account_ids("tax_expense", "OFS")
    v, r = _first(rows, IS_SJ, ids, col, NAMES["tax_expense"])
    if v is None:
        return None
    pretax = _pretax(rows, col)
    ni = _ni_total(rows, col)
    disc, _ = _first(rows, IS_SJ, ("ifrs-full_ProfitLossFromDiscontinuedOperations",), col)
    if pretax is not None and ni is not None:
        cont = ni - (disc or 0.0)
        expected = pretax - cont
        if abs(abs(v) - abs(expected)) <= max(1_000_000.0, abs(expected) * 0.005):
            return abs(v) if expected >= 0 else -abs(v)
    lab = _label(r)
    if "수익" in lab and "비용" not in lab:
        return -abs(v)
    if "비용" in lab and "수익" not in lab:
        return abs(v)
    return v


def _pretax(rows, col):
    ids = _account_ids("pretax_income", "OFS")
    v, r = _first(rows, IS_SJ, ids, col, NAMES["pretax_income"], prefer=lambda x: _is_continuing(x))
    return _loss_sign(v, r)


def _equity_total(rows, col):
    v, _ = _first(rows, ("BS",), ("ifrs-full_Equity",), col, NAMES["equity_total"])
    return v


def _equity_parent(rows, col):
    v, _ = _first(rows, ("BS",), ("ifrs-full_EquityAttributableToOwnersOfParent",), col)
    if v is not None:
        return v
    for x in rows:
        if x.get("sj_div") != "BS":
            continue
        lab = _label(x)
        if ("지배기업" in lab or "지배주주" in lab) and "비지배" not in lab and "자본금" not in lab:
            pv = num(x.get(col))
            if pv is not None:
                return pv
    total = _equity_total(rows, col)
    nci, _ = _first(rows, ("BS",), ("ifrs-full_NoncontrollingInterests",), col)
    if total is not None and nci is not None:
        return total - nci
    return None


def line_value(rows, field: str, fs: str, col: str):
    """Canonical field value from one DART file's rows and one column, or None."""
    if isinstance(rows, dict):
        rows = rows.get("list") or []
    rows = [r for r in (rows or []) if isinstance(r, dict)]
    if field == "net_income":
        if fs == "CFS":
            v = _ni_parent(rows, col)
            return v if v is not None else _ni_total(rows, col)
        v = _ni_total(rows, col)
        return v if v is not None else _ni_parent(rows, col)
    if field == "total_equity":
        if fs == "CFS":
            return _equity_parent(rows, col)
        return _equity_total(rows, col)
    if field == "total_assets":
        v, _ = _first(rows, ("BS",), ("ifrs-full_Assets",), col, NAMES["total_assets"])
        if not v:
            v2, _ = _first(rows, ("BS",), ("ifrs-full_EquityAndLiabilities",), col,
                           {"부채와자본총계", "자본과부채총계", "부채및자본총계"})
            v = v2 if v2 else v
        return v
    if field == "total_liabilities":
        v, _ = _first(rows, ("BS",), ("ifrs-full_Liabilities",), col, NAMES["total_liabilities"])
        return v
    if field == "cash":
        v, _ = _first(rows, ("BS",), CASH_IDS, col)
        return v
    if field == "eps":
        names = {"기본주당이익", "기본주당순이익", "기본주당순손실"}
        v, r = _first(rows, IS_SJ, EPS_IDS, col, names)
        # A taxonomy id can also label a continuing-operations-only EPS line.
        # Prefer a non-continuing total line and never use the continuing line alone.
        if r is not None and _is_continuing(r):
            v, _ = _first(rows, IS_SJ, (), col, names)
        return v
    if field == "tax_expense":
        return _tax(rows, col)
    if field == "pretax_income":
        return _pretax(rows, col)
    ids = _account_ids(field, fs)
    v, r = _first(rows, IS_SJ, ids, col, NAMES.get(field))
    if field == "operating_profit":
        v = _loss_sign(v, r)
    return v


class RawSource:
    """Looks up {root}/{code}/{y}_{q}_{fs}.json.gz across ordered roots."""

    def __init__(self, roots):
        self.roots = [Path(r) for r in roots]
        self._cache = {}
        self.skipped_reprt = 0

    def _load(self, path: Path):
        if path in self._cache:
            return self._cache[path]
        try:
            data = path.read_bytes()
            try:
                data = gzip.decompress(data)
            except (OSError, EOFError):
                pass
            rows = json.loads(data)
        except Exception:
            rows = None
        if isinstance(rows, dict):
            rows = rows.get("list") or []
        if not isinstance(rows, list):
            rows = None
        self._cache[path] = rows
        return rows

    def files(self, code, by, bq, fs):
        slots = (0, 4) if bq == 0 else (bq,)
        for root in self.roots:
            for slot in slots:
                p = root / str(code) / f"{by}_{slot}_{fs}.json.gz"
                if not p.exists():
                    continue
                rows = self._load(p)
                if rows is None:
                    continue
                rc = {str(r.get("reprt_code")) for r in rows if isinstance(r, dict) and r.get("reprt_code")}
                if rc and REPRT[bq] not in rc:
                    self.skipped_reprt += 1
                    continue
                yield p, rows

    def value(self, code, by, bq, fs, field, col):
        """(value, path, had_file)."""
        had = False
        for p, rows in self.files(code, by, bq, fs):
            had = True
            v = line_value(rows, field, fs, col)
            if v is not None:
                return v, p, True
        return None, None, had


def fiscal_key_fn(fiscal_months: dict | None = None, reits=(), assume_december=False):
    """Returns key(code, fy, q) -> (DART bsns_year, slot)."""
    if assume_december:
        return lambda code, fy, q: (int(fy), int(q))
    if fiscal_months is not None:
        reit_set = set(reits)

        def key(code, fy, q):
            f = int(fiscal_months.get(str(code), 12))
            if f == 12 or q not in (1, 2, 3) or str(code) in reit_set:
                return int(fy), int(q)
            end_month = (f + 3 * q - 1) % 12 + 1
            return (int(fy) - 1 if end_month > f else int(fy)), int(q)
        return key
    sys.path.insert(0, str(ROOT))
    import fin_norm  # noqa: WPS433 - fiscal key map only
    return lambda code, fy, q: tuple(int(x) for x in fin_norm.dart_key_for_fiscal(str(code), int(fy), int(q)))


def _truthy(s) -> bool:
    return str(s or "").strip().lower() in ("1", "true", "t", "yes", "y")


def expected_value(src: RawSource, key, code, year, quarter, is_annual, fs, field, restated=False):
    """Returns dict(value, status_if_missing, how, files)."""
    code = str(code).zfill(6)
    year = int(year)
    # financial_data stores annual rows with quarter=NULL.  Owner CSVs preserve
    # that business key, while the raw-file convention uses slot 0 for annuals.
    quarter_text = "" if quarter is None else str(quarter).strip()
    quarter = 0 if is_annual and quarter_text == "" else int(quarter_text)
    annual = is_annual or quarter == 0
    balance = field in BALANCE_FIELDS
    ry = year + 1 if restated else year
    parts = []  # (sign, (by, bq), col)
    if annual:
        how = "annual"
        parts.append((1, (ry, 0), "frmtrm_amount" if restated else "thstrm_amount"))
    elif quarter in (1, 2, 3):
        if balance:
            if restated:
                return {"value": None, "missing": "no_line", "how": "restated_balance_unavailable", "files": ""}
            how = f"q{quarter}_balance"
            parts.append((1, key(code, ry, quarter), "thstrm_amount"))
        else:
            how = f"q{quarter}_3m"
            parts.append((1, key(code, ry, quarter), "frmtrm_q_amount" if restated else "thstrm_amount"))
    elif quarter == 4:
        if balance:
            how = "q4_balance_from_annual"
            parts.append((1, (ry, 0), "frmtrm_amount" if restated else "thstrm_amount"))
        else:
            how = "q4_annual_minus_q3_cum"
            parts.append((1, (ry, 0), "frmtrm_amount" if restated else "thstrm_amount"))
            parts.append((-1, key(code, ry, 3), "frmtrm_add_amount" if restated else "thstrm_add_amount"))
    else:
        return {"value": None, "missing": "no_line", "how": f"bad_quarter_{quarter}", "files": ""}
    total = 0.0
    files = []
    for sign, (by, bq), col in parts:
        v, p, had = src.value(code, by, bq, fs, field, col)
        if not had:
            return {"value": None, "missing": "no_file", "how": how, "files": ";".join(files) + f";missing {by}_{bq}_{fs}"}
        if v is None:
            return {"value": None, "missing": "no_line", "how": how, "files": ";".join(files) + f";noline {by}_{bq}_{fs}:{col}"}
        files.append(f"{p}:{col}")
        total += sign * v
    if restated:
        how = "restated_" + how
    return {"value": total, "missing": None, "how": how, "files": ";".join(files)}


def classify(owner, exp, tol):
    if owner is None:
        return "mismatch"
    if abs(owner - exp) <= tol:
        return "match"
    if abs(abs(owner) - abs(exp)) <= tol:
        return "sign_only"
    return "mismatch"


def row_key(r):
    v = num(r.get("after") if r.get("after") not in (None, "") else r.get("new_value"))
    annual = _truthy(r.get("is_annual")) or str(r.get("quarter")).strip() == "0"
    return (str(r.get("stock_code")).zfill(6), int(r["year"]), int(r["quarter"]), annual,
            (r.get("report_type") or "").upper(), r.get("field"), None if v is None else round(v))


def load_checked(paths):
    keys = set()
    for p in paths or ():
        with open(p, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                try:
                    keys.add(row_key(r))
                except (KeyError, ValueError):
                    continue
    return keys


def check_rows(rows, src, key, restated=False, tol=0.5, checked=None):
    out = []
    for r in rows:
        code = str(r.get("stock_code")).zfill(6)
        fs = (r.get("report_type") or "").upper()
        field = r.get("field")
        raw_owner = r.get("after") if r.get("after") not in (None, "") else r.get("new_value")
        owner = num(raw_owner)
        res = dict(stock_code=code, year=r.get("year"), quarter=r.get("quarter"),
                   is_annual=r.get("is_annual", ""), report_type=fs, field=field,
                   row_id=r.get("row_id", ""), owner_value=raw_owner)
        if field not in FIELDS:
            res.update(expected="", diff="", status="no_line", how=f"unsupported_field", files="")
        else:
            e = expected_value(src, key, code, r["year"], r["quarter"], _truthy(r.get("is_annual")),
                               fs, field, restated=restated)
            if e["value"] is None:
                res.update(expected="", diff="", status=e["missing"], how=e["how"], files=e["files"])
            else:
                st = classify(owner, e["value"], tol)
                res.update(expected=repr(e["value"]),
                           diff="" if owner is None else repr(owner - e["value"]),
                           status=st, how=e["how"], files=e["files"])
        if checked is not None:
            res["previously_checked"] = row_key(r) in checked
        out.append(res)
    return out


def summarize(results):
    s = Counter(r["status"] for r in results)
    d = {k: s.get(k, 0) for k in STATUSES}
    d["total"] = len(results)
    if results and "previously_checked" in results[0]:
        un = [r for r in results if not r["previously_checked"]]
        d["unchecked_total"] = len(un)
        d["unchecked_by_status"] = dict(Counter(r["status"] for r in un))
    return d


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lists", nargs="+")
    ap.add_argument("--restated", action="store_true", help="2022 restated mode: Y+1 reports' prior-period columns")
    ap.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT))
    ap.add_argument("--staging-glob", action="append", default=None,
                    help=f"staging dirs searched after the raw root (default {DEFAULT_STAGING_GLOB})")
    ap.add_argument("--no-staging", action="store_true")
    ap.add_argument("--fiscal-map", help="JSON {\"months\": {code: month}, \"reit\": [codes]}")
    ap.add_argument("--assume-december", action="store_true", help="ignore non-December fiscal mapping")
    ap.add_argument("--checked", action="append", default=[], help="CSV(s) of rows already confirmed earlier")
    ap.add_argument("--tol", type=float, default=0.5, help="absolute KRW tolerance (default 0.5)")
    ap.add_argument("--out", help="result CSV path")
    a = ap.parse_args(argv)

    roots = [a.raw_root]
    if not a.no_staging:
        for g in (a.staging_glob or [DEFAULT_STAGING_GLOB]):
            roots.extend(sorted(glob.glob(g)))
    src = RawSource(roots)
    if a.fiscal_map:
        m = json.loads(Path(a.fiscal_map).read_text())
        key = fiscal_key_fn(m.get("months", {}), m.get("reit", ()))
    else:
        key = fiscal_key_fn(assume_december=a.assume_december)
    checked = load_checked(a.checked) if a.checked else None

    rows = []
    for p in a.lists:
        rows.extend(read_csv(p))
    results = check_rows(rows, src, key, restated=a.restated, tol=a.tol, checked=checked)
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        cols = list(results[0].keys()) if results else ["status"]
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=cols)
            w.writeheader()
            w.writerows(results)
    summary = summarize(results)
    summary["lists"] = a.lists
    summary["restated"] = a.restated
    summary["roots"] = len(roots)
    summary["skipped_reprt_mismatch_files"] = src.skipped_reprt
    print(json.dumps(summary, ensure_ascii=False))
    return 1 if summary["mismatch"] else 0


if __name__ == "__main__":
    sys.exit(main())
