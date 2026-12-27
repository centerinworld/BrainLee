"""Gated catch-up for newly reported quarterly DART periods.

The command is deliberately split into a read-only planning/build phase and an
explicit insert-only apply phase.  It does not repair an existing ledger row;
those differences are emitted in ``corrections.json`` for the normal three-step
review process.
"""
from __future__ import annotations

import argparse
import fcntl
import gzip
import hashlib
import json
import logging
import os
import re
import signal
import sys
import time
from datetime import date, datetime, timedelta, timezone
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable

import pandas as pd
import httpx

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import collect_dart_cashflow_batch as cashflow  # noqa: E402
import data_collector as dcm  # noqa: E402
import fin_norm  # noqa: E402
from dart_key_manager import RotatingOpenDartReader, is_quota_error  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402

logger = logging.getLogger(__name__)

APPROVAL_REF = "standing_quarter_catchup_gated_inserts_20261121"
STATUS_PATH = ROOT / "research_outputs" / "quarter_catchup" / "status.json"
LOCK_PATH = ROOT / "research_outputs" / "quarter_catchup" / ".catchup.lock"
DAILY_SUMMARY_DIR = ROOT / "research_outputs" / "quarter_catchup"
ALERT_WINDOW_DAYS = 30
PROCESSED_PATH = ROOT / "research_outputs" / "quarter_catchup" / "processed_rcept.json"
REPORT_CODES = {1: "11013", 2: "11012", 3: "11014", 4: "11011"}
FINANCIAL_FIELDS = (
    "revenue", "operating_profit", "net_income", "total_assets",
    "total_liabilities", "total_equity",
)
CASH_FIELDS = ("operating_cf", "investing_cf", "financing_cf", "capex")
CASH_LEDGER_FIELDS = CASH_FIELDS + ("cash_end", "depreciation")
RAW_IDS = {
    "revenue": ("ifrs-full_Revenue",),
    "operating_profit": ("dart_OperatingIncomeLoss", "ifrs-full_OperatingIncomeLoss",
                          "ifrs-full_ProfitLossFromOperatingActivities"),
    "net_income": {
        "CFS": ("ifrs-full_ProfitLossAttributableToOwnersOfParent",),
        "OFS": ("ifrs-full_ProfitLoss",),
    },
    "total_assets": ("ifrs-full_Assets",),
    "total_liabilities": ("ifrs-full_Liabilities",),
    "total_equity": {
        "CFS": ("ifrs-full_EquityAttributableToOwnersOfParent",),
        "OFS": ("ifrs-full_Equity",),
    },
}
REPORT_SUFFIX = re.compile(r"\((\d{4})\.(\d{2})\)")


class QuotaStopped(RuntimeError):
    """All configured DART keys were exhausted; stop without guessing."""

    def __init__(self, message, *, raw=None, holds=None, deferred=None):
        super().__init__(message)
        self.raw = raw or {}
        self.holds = holds or []
        self.deferred = deferred or []


class CatchupBudgetStopped(RuntimeError):
    """The bounded event run stopped between filings; resume from its cursor."""

    def __init__(self, message, *, raw=None, holds=None, deferred=None, completed=None):
        super().__init__(message)
        self.raw = raw or {}
        self.holds = holds or []
        self.deferred = deferred or []
        self.completed = completed or []


class DartCallTimeout(TimeoutError):
    """One DART call exceeded its per-call budget."""


class CatchupLockBusy(RuntimeError):
    """Another immediate refresh or safety sweep owns the catch-up lock."""


def _as_number(value: Any) -> float | None:
    if value in (None, "", "-"):
        return None
    try:
        value = float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None
    return None if value != value else value


def _period_from_disclosure(code: str, report_name: str) -> dict[str, Any] | None:
    match = REPORT_SUFFIX.search(str(report_name or ""))
    if not match:
        return None
    calendar_year, month = int(match.group(1)), int(match.group(2))
    is_annual = "사업보고서" in str(report_name)
    fiscal = fin_norm.fiscal_key_from_period_end(
        str(code), f"{calendar_year:04d}{month:02d}", is_annual,
    )
    if not fiscal:
        return None
    year, quarter = fiscal
    if is_annual:
        quarter = 4
    if quarter not in REPORT_CODES:
        return None
    dart_year, dart_quarter = fin_norm.dart_key_for_fiscal(str(code), year, quarter)
    return {
        "year": year,
        "quarter": quarter,
        "period": f"{calendar_year:04d}.{month:02d}",
        "dart_year": dart_year,
        "dart_quarter": dart_quarter,
        "report_code": REPORT_CODES[quarter],
        "is_annual": quarter == 4,
    }


def select_targets(conn, latest_periods: int = 2, *, stock_codes: list[str] | None = None,
                   rcept_dates: list[str] | None = None,
                   include_existing: bool = False) -> list[dict[str, Any]]:
    """Select the newest two reported periods per listed common stock.

    The disclosure suffix is the source period; fiscal normalization is done by
    :func:`fin_norm.fiscal_key_from_period_end`, so non-December filers do not
    get a calendar-year key by accident.
    """
    clauses = [
        "(d.report_nm LIKE '%분기보고서%' OR d.report_nm LIKE '%반기보고서%' OR d.report_nm LIKE '%사업보고서%')",
    ]
    params: list[Any] = []
    if stock_codes:
        clauses.append("d.stock_code IN (" + ",".join("?" for _ in stock_codes) + ")")
        params.extend(str(code) for code in stock_codes)
    if rcept_dates:
        clauses.append("REPLACE(d.rcept_dt, '-', '') IN (" + ",".join("?" for _ in rcept_dates) + ")")
        params.extend(str(value).replace("-", "") for value in rcept_dates)
    rows = conn.execute(
        f"""
        SELECT d.stock_code, d.report_nm, d.rcept_no, d.rcept_dt
        FROM dart_disclosures d
        JOIN stock_universe u ON u.stock_code = d.stock_code
        WHERE u.stock_type = '보통주'
          AND {' AND '.join(clauses)}
        """, params
    ).fetchall()
    by_code: dict[str, dict[tuple[int, int], dict[str, Any]]] = {}
    for row in rows:
        code, report_name, rcept_no, rcept_dt = row[:4]
        parsed = _period_from_disclosure(str(code), str(report_name or ""))
        if not parsed:
            continue
        item = {
            "stock_code": str(code), "report_nm": str(report_name),
            "rcept_no": rcept_no, "rcept_dt": rcept_dt, **parsed,
        }
        key = (parsed["year"], parsed["quarter"])
        old = by_code.setdefault(str(code), {}).get(key)
        if old is None or (str(rcept_dt or ""), str(rcept_no or "")) > (
            str(old.get("rcept_dt") or ""), str(old.get("rcept_no") or ""),
        ):
            by_code[str(code)][key] = item

    selected: list[dict[str, Any]] = []
    for code, periods in by_code.items():
        values = sorted(
            periods.values(),
            key=lambda x: (x["period"], str(x.get("rcept_dt") or "")),
            reverse=True,
        )
        for item in values[:latest_periods]:
            key = (code, item["year"], item["quarter"])
            fin_missing = []
            for fs in ("CFS", "OFS"):
                found = conn.execute(
                    """
                    SELECT 1 FROM financial_data
                    WHERE stock_code=? AND year=? AND quarter=?
                      AND COALESCE(CAST(is_annual AS INTEGER), 0)=? AND COALESCE(report_type, 'CFS')=?
                    LIMIT 1
                    """,
                    (*key, int(item["is_annual"]), fs),
                ).fetchone()
                if not found:
                    fin_missing.append(fs)
            cf_found = conn.execute(
                """
                SELECT 1 FROM cash_flow_data
                WHERE stock_code=? AND year=? AND quarter=?
                  AND COALESCE(CAST(is_annual AS INTEGER), 0)=?
                LIMIT 1
                """,
                (*key, int(item["is_annual"])),
            ).fetchone()
            financial_review = ["CFS", "OFS"] if include_existing else list(fin_missing)
            if fin_missing or not cf_found or include_existing:
                selected.append({
                    **item,
                    "financial_missing": fin_missing,
                    "financial_review": financial_review,
                    "cashflow_missing": not bool(cf_found),
                    "cashflow_review": bool(include_existing),
                })
    selected.sort(key=lambda x: (str(x.get("period") or ""), str(x.get("rcept_dt") or ""), str(x.get("stock_code") or "")), reverse=True)
    kept: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    for item in selected:
        code = str(item["stock_code"])
        if counts.get(code, 0) >= latest_periods:
            continue
        kept.append(item)
        counts[code] = counts.get(code, 0) + 1
    return kept


def _raw_path(target: dict[str, Any], report_type: str) -> Path:
    return fin_norm.RAW_DART / str(target["stock_code"]) / (
        f"{target['dart_year']}_{target['dart_quarter']}_{report_type}.json.gz"
    )


def _load_raw(path: Path) -> list[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        value = json.load(fh)
    if isinstance(value, dict):
        value = value.get("list", [])
    return list(value or [])


def _load_matching_raw(path: Path, target_rcept_no: Any) -> list[dict[str, Any]] | None:
    """Return a successful cache for this filing, or None when it must refresh.

    Older files are plain row lists.  Their row-level ``rcept_no`` is retained
    as the compatibility metadata; new files have explicit top-level status and
    filing metadata.
    """
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
        if isinstance(payload, dict):
            status = str(payload.get("status", ""))
            rows = payload.get("list", [])
            stored_rcept_no = payload.get("rcept_no")
            if status not in {"", "000"} or not isinstance(rows, list):
                return None
        elif isinstance(payload, list):
            rows = payload
            statuses = {str(row.get("status")) for row in rows if isinstance(row, dict) and row.get("status") is not None}
            if statuses and statuses != {"000"}:
                return None
            stored_rcept_no = None
        else:
            return None
        row_rcepts = {str(row.get("rcept_no")) for row in rows if isinstance(row, dict) and row.get("rcept_no") is not None}
        if stored_rcept_no is None:
            if len(row_rcepts) != 1:
                return None
            stored_rcept_no = next(iter(row_rcepts))
        if str(stored_rcept_no) != str(target_rcept_no):
            return None
        return list(rows)
    except (OSError, EOFError, gzip.BadGzipFile, json.JSONDecodeError, TypeError, ValueError):
        return None


def _reader_fetch(reader, target: dict[str, Any], report_type: str,
                  *, call_timeout_seconds: float | None = None) -> list[dict[str, Any]]:
    def call():
        return reader.finstate_all(
            str(target["stock_code"]), int(target["dart_year"]),
            str(target["report_code"]), fs_div=report_type,
        )

    if call_timeout_seconds is None or not hasattr(signal, "setitimer"):
        result = call()
    else:
        def alarm(_signum, _frame):
            raise DartCallTimeout(f"DART {target['stock_code']} {report_type} call exceeded {call_timeout_seconds:g}s")
        previous = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, alarm)
        signal.setitimer(signal.ITIMER_REAL, max(0.1, float(call_timeout_seconds)))
        try:
            result = call()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, previous)
    if result is None or getattr(result, "empty", False):
        return []
    if hasattr(result, "to_dict"):
        return result.to_dict(orient="records")
    return list(result)


def fetch_raw(reader, targets: list[dict[str, Any]], *, force_refresh: bool = False,
              deadline: float | None = None, call_timeout_seconds: float | None = None) -> tuple[dict[tuple[str, int, int, str], list[dict[str, Any]]], list[dict[str, Any]]]:
    """Fill raw responses, stopping on exhausted DART quota.

    An event run reviews a new ``rcept_no``.  It must refetch the period even
    when the period cache exists; otherwise an amended filing would be compared
    with the previous filing's raw payload and no correction could be found.
    """
    raw: dict[tuple[str, int, int, str], list[dict[str, Any]]] = {}
    holds: list[dict[str, Any]] = []
    completed: list[dict[str, Any]] = []
    for target_index, target in enumerate(targets):
        for fs in ("CFS", "OFS"):
            if deadline is not None and time.monotonic() >= deadline:
                deferred = [{**pending, "reason": "time_budget_deferred", "cursor_index": target_index}
                             for pending in targets[target_index:]]
                raise CatchupBudgetStopped("catch-up time budget reached", raw=raw, holds=holds,
                                           deferred=deferred, completed=completed)
            path = _raw_path(target, fs)
            try:
                rows = (_load_matching_raw(path, target.get("rcept_no"))
                        if path.exists() and force_refresh else
                        _load_raw(path) if path.exists() else None)
                if rows is None:
                    rows = _reader_fetch(reader, target, fs, call_timeout_seconds=call_timeout_seconds)
                    if not rows:
                        holds.append({**target, "report_type": fs, "reason": "raw_empty"})
                        continue
                    dcm.DataCollector._save_dart_raw_response(
                        target["stock_code"], target["year"], target["quarter"], fs, rows,
                    )
                raw[(target["stock_code"], target["year"], target["quarter"], fs)] = rows
            except (DartCallTimeout, httpx.TimeoutException) as exc:
                holds.append({**target, "report_type": fs, "reason": "dart_call_timeout", "error": str(exc)[:300]})
                deferred = [{**pending, "reason": "time_budget_deferred", "cursor_index": target_index}
                             for pending in targets[target_index + 1:]]
                raise CatchupBudgetStopped(str(exc), raw=raw, holds=holds,
                                           deferred=deferred, completed=completed) from exc
            except Exception as exc:
                if is_quota_error(exc) or "exhausted" in str(exc).lower():
                    deferred = [
                        {**pending, "report_type": pending_fs, "reason": "dart_quota_deferred"}
                        for pending in targets
                        for pending_fs in ("CFS", "OFS")
                        if (pending["stock_code"], pending["year"], pending["quarter"], pending_fs) not in raw
                    ]
                    raise QuotaStopped(str(exc), raw=raw, holds=holds, deferred=deferred) from exc
                holds.append({**target, "report_type": fs, "reason": "raw_fetch_error", "error": str(exc)[:300]})
        completed.append(target)
    return raw, holds


_LOSS_ONLY_LABELS = {
    "operating_profit": {"영업손실", "분기영업손실", "반기영업손실"},
    "net_income": {"당기순손실", "분기순손실", "반기순손실"},
}
_EXTRA_PLAIN_LABELS = {
    "revenue": {"매출액", "영업수익", "매출", "매출및지분법손익", "수익매출액", "영업수익매출액", "매출액영업수익"},
    "net_income": {"당기순이익손실", "분기순이익손실", "반기순이익손실"},
}


# DART 라벨 앞의 열거 접두(Ⅰ., VII., 1., 1))만 제거한다. 부분문자열 매칭이 아니다.
_ENUM_PREFIX = re.compile(r"^(?:[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]|[IVX]{1,4}|\d{1,2})[.)]")


def _norm_label(value: Any) -> str:
    text = re.sub(r"\s+|[()（）]", "", str(value or ""))
    return _ENUM_PREFIX.sub("", text)


def _signed(field: str, value: Any, label: str) -> Any:
    """'영업손실'·'분기순손실'처럼 손실만 표기한 라벨의 양수 표기를 부호 반전."""
    if isinstance(value, (int, float)) and value > 0 and label in _LOSS_ONLY_LABELS.get(field, ()):
        return -value
    return value


def _loss_magnitudes(rows: list[dict[str, Any]], field: str) -> set[float]:
    """같은 손익계산서가 '손실' 라벨로 양수 표기한 값들의 절대값.

    DART는 '분기순손실 32,892,071,169'처럼 손실을 양수로 적고, 지배 귀속 행은
    '지배기업 소유주지분'이라는 부호 없는 라벨을 쓴다(192410). 같은 금액이
    손실 라벨 행과 일치할 때만 부호를 맞춘다(금액 동일 조건).
    """
    labels = _LOSS_ONLY_LABELS.get(field, ())
    out = set()
    for row in rows:
        if str(row.get("sj_div") or "").upper() not in {"IS", "CIS"}:
            continue
        if _norm_label(row.get("account_nm")) not in labels:
            continue
        value = _as_number(row.get("thstrm_amount"))
        if isinstance(value, (int, float)) and value > 0:
            out.add(abs(value))
    return out


def _raw_nci(rows: list[dict[str, Any]]) -> float | None:
    """비지배지분 '정확' 라벨/ID만. '비지배지분부채'(100790) 같은 부채행은 제외."""
    for row in rows:
        if str(row.get("sj_div") or "").upper() != "BS":
            continue
        if (row.get("account_id") == "ifrs-full_NoncontrollingInterests"
                or _norm_label(row.get("account_nm")) == "비지배지분"):
            value = _as_number(row.get("thstrm_amount"))
            if value is not None:
                return value
    return None


def _raw_total_equity(rows: list[dict[str, Any]], report_type: str) -> float | None | str:
    """BS 항등식용 자본총계(비지배 포함). 페이로드 total_equity는 지배 귀속 유지."""
    values = {
        _as_number(row.get("thstrm_amount"))
        for row in rows
        if row.get("account_id") == "ifrs-full_Equity"
        and str(row.get("sj_div") or "").upper() == "BS"
    }
    values.discard(None)
    if len(values) == 1:
        return next(iter(values))
    if len(values) > 1:
        return "AMBIGUOUS"
    parent = _raw_value(rows, "total_equity", report_type)
    if not isinstance(parent, (int, float)):
        return None
    nci = _raw_nci(rows)
    return parent if nci is None else parent + nci


def _cfs_identity_gap(rows: list[dict[str, Any]], assets, liabilities, report_type: str):
    parent = _raw_value(rows, "total_equity", report_type)
    # Ambiguous raw equity must fail closed; do not pass the sentinel to float().
    if not all(isinstance(value, (int, float)) for value in (assets, liabilities, parent)):
        return None
    return fin_norm.cfs_balance_identity_gap(assets, liabilities, parent, _raw_nci(rows) or 0)


def _raw_value(rows: list[dict[str, Any]], field: str, report_type: str) -> float | None | str:
    ids = RAW_IDS[field]
    if isinstance(ids, dict):
        ids = ids[report_type]
    statement = {"revenue", "operating_profit", "net_income"}
    sj = {"IS", "CIS"} if field in statement else {"BS"}

    matches: list[tuple[float, str]] = []
    for row in rows:
        if row.get("account_id") in ids and str(row.get("sj_div") or "").upper() in sj:
            value = _as_number(row.get("thstrm_amount"))
            if value is not None:
                matches.append((value, _norm_label(row.get("account_nm"))))
    values = {value for value, _label in matches}
    if field in ("total_assets", "total_liabilities"):
        values.discard(0)  # 008040: 표준ID 0원 행은 EquityAndLiabilities fallback으로 보낸다
    loss_amounts = _loss_magnitudes(rows, field)
    if values:
        if len(values) == 1:
            value = next(iter(values))
            label = next(lbl for val, lbl in matches if val == value)
            value = _signed(field, value, label)
            if value > 0 and abs(value) in loss_amounts:
                value = -value
            return value
        return "AMBIGUOUS"

    nci = _raw_nci(rows)
    parent_labels = {
        "net_income": {"지배기업소유주지분당기순이익", "지배기업의소유주에게귀속되는당기순이익",
                       "지배기업소유주에게귀속되는당기순이익", "지배주주지분당기순이익"},
        "total_equity": {"지배기업소유주지분", "지배기업의소유주에게귀속되는자본", "지배주주지분"},
    }
    plain_labels = {
        "net_income": {"당기순이익", "당기순손익", "분기순이익", "반기순이익"}
                      | _EXTRA_PLAIN_LABELS["net_income"]
                      | _LOSS_ONLY_LABELS["net_income"],
        "operating_profit": {"영업이익", "영업이익손실", "분기영업이익", "반기영업이익"}
                            | _LOSS_ONLY_LABELS["operating_profit"],
        "total_equity": {"자본총계", "자본총액"},
    }
    if field == "revenue":
        allowed = set(_EXTRA_PLAIN_LABELS["revenue"])
    else:
        allowed = parent_labels.get(field, set()) if report_type == "CFS" else plain_labels.get(field, set())
        if report_type == "CFS" and nci is None:
            allowed |= plain_labels.get(field, set())
    fallback = [
        (value, _norm_label(row.get("account_nm")))
        for row in rows
        if str(row.get("sj_div") or "").upper() in sj
        and _norm_label(row.get("account_nm")) in allowed
        and (value := _as_number(row.get("thstrm_amount"))) is not None
    ]
    fallback_values = {value for value, _label in fallback}
    if len(fallback_values) == 1:
        value = next(iter(fallback_values))
        label = next(lbl for val, lbl in fallback if val == value)
        value = _signed(field, value, label)
        if value > 0 and abs(value) in loss_amounts:
            value = -value
        return value
    if len(fallback_values) > 1:
        return "AMBIGUOUS"

    if field == "total_assets":
        alt = {
            _as_number(row.get("thstrm_amount"))
            for row in rows
            if str(row.get("sj_div") or "").upper() == "BS"
            and (row.get("account_id") == "ifrs-full_EquityAndLiabilities"
                 or _norm_label(row.get("account_nm")) in {"자본과부채총계", "자산총계"})
        }
        alt.discard(None)
        alt.discard(0)
        if len(alt) == 1:
            return next(iter(alt))
        if len(alt) > 1:
            return "AMBIGUOUS"
    if field == "total_liabilities":
        assets = _raw_value(rows, "total_assets", report_type)
        equity_total = _raw_total_equity(rows, report_type)
        if isinstance(assets, (int, float)) and isinstance(equity_total, (int, float)):
            return float(assets) - float(equity_total)
    return None


def _raw_cf_value(rows: list[dict[str, Any]], field: str) -> float | None:
    """collect_dart_cashflow_batch와 동일한 표준ID·정확라벨 추출기 사용."""
    return cashflow.extract_cf_values(rows).get(field)


def _previous_period(year: int, quarter: int) -> tuple[int, int, bool]:
    if quarter == 1:
        return year - 1, 4, True
    return year, quarter - 1, False


def _previous_assets(conn, target: dict[str, Any], report_type: str) -> float | None:
    year, quarter, annual = _previous_period(target["year"], target["quarter"])
    row = conn.execute(
        """
        SELECT total_assets FROM financial_data
        WHERE stock_code=? AND year=? AND quarter=?
          AND COALESCE(CAST(is_annual AS INTEGER), 0)=? AND COALESCE(report_type, 'CFS')=?
        ORDER BY id DESC LIMIT 1
        """,
        (target["stock_code"], year, quarter, int(annual), report_type),
    ).fetchone()
    return _as_number(row[0]) if row and row[0] is not None else None


def _snapshot(conn, target: dict[str, Any], report_type: str) -> dict[str, float]:
    try:
        row = conn.execute(
            """
            SELECT revenue, operating_profit, net_income, total_assets,
                   total_liabilities, total_equity
            FROM financial_source_snapshot
            WHERE stock_code=? AND year=? AND quarter=?
              AND COALESCE(CAST(is_annual AS INTEGER), 0)=? AND COALESCE(report_type, 'CFS')=?
              AND LOWER(COALESCE(data_source, '')) LIKE 'fnguide%'
            ORDER BY fetched_at DESC LIMIT 1
            """,
            (target["stock_code"], target["year"], target["quarter"], int(target["is_annual"]), report_type),
        ).fetchone()
    except Exception:
        return {}
    if not row:
        return {}
    return {field: _as_number(row[i]) for i, field in enumerate(FINANCIAL_FIELDS) if row[i] is not None}


def financial_gates(conn, target: dict[str, Any], report_type: str,
                    rows: list[dict[str, Any]], payload: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    """Apply RAW, BS identity, scale, FnGuide, and FX gates."""
    reasons: list[dict[str, Any]] = []
    currencies = {str(r.get("currency")).upper() for r in rows if r.get("currency") not in (None, "")}
    if currencies - {"KRW"}:
        reasons.append({"reason": "fx_filer", "currency": sorted(currencies)})

    raw_bad = {}
    for field in FINANCIAL_FIELDS:
        actual = _raw_value(rows, field, report_type)
        expected = _as_number(payload.get(field))
        if expected is None:
            continue
        if actual == "AMBIGUOUS":
            raw_bad[field] = "raw_ambiguous"
        elif actual is None:
            raw_bad[field] = "raw_line_missing"
        elif abs(expected - actual) > 1:
            raw_bad[field] = {"payload": expected, "raw": actual}
    if raw_bad:
        reasons.append({"reason": "raw_mismatch", "detail": raw_bad})

    assets = _raw_value(rows, "total_assets", report_type)
    liabilities = _raw_value(rows, "total_liabilities", report_type)
    # 정책(docs/FINANCIAL_STATEMENTS.md:41): 페이로드 total_equity는 지배 귀속이지만,
    # BS 항등식은 자본총계(비지배 포함)로 검산한다. 음의 비지배지분을 오탐하지 않기 위함.
    equity_total = _raw_total_equity(rows, report_type)
    identity_gap = (_cfs_identity_gap(rows, assets, liabilities, report_type)
                    if report_type == "CFS" else
                    (None if not all(isinstance(x, (int, float)) for x in (assets, liabilities, equity_total))
                     else float(assets) - float(liabilities) - float(equity_total)))
    if identity_gap is None:
        reasons.append({"reason": "bs_identity_missing"})
    elif abs(identity_gap) > 2_000_000:
        reasons.append({"reason": "bs_identity", "assets": assets, "liabilities": liabilities,
                        "equity": _raw_value(rows, "total_equity", report_type),
                        "nci": _raw_nci(rows) or 0, "gap": identity_gap})

    previous = _previous_assets(conn, target, report_type)
    current = _as_number(payload.get("total_assets"))
    if current is None or previous in (None, 0):
        reasons.append({"reason": "scale_previous_missing", "previous_assets": previous})
    elif not 0.5 <= current / previous <= 2.0:
        reasons.append({"reason": "scale_vs_previous", "current_assets": current, "previous_assets": previous})

    snapshot = _snapshot(conn, target, report_type)
    fnguide_bad = {}
    for field, external in snapshot.items():
        current_value = _as_number(payload.get(field))
        if current_value is not None and abs(current_value - external) > max(2_000_000, abs(external) * 0.005):
            fnguide_bad[field] = {"payload": current_value, "fnguide": external}
    if fnguide_bad:
        reasons.append({"reason": "fnguide_mismatch", "detail": fnguide_bad})
    return not reasons, reasons


def cashflow_gates(rows: list[dict[str, Any]], values: dict[str, Any]) -> tuple[bool, list[dict[str, Any]]]:
    bad = {}
    for field in CASH_FIELDS:
        expected = _as_number(values.get(field))
        actual = _raw_cf_value(rows, field)
        if expected is None:
            continue
        if actual is None or abs(expected - actual) > 1:
            bad[field] = {"payload": expected, "raw": actual}
    return not bad, ([{"reason": "cashflow_raw_mismatch", "detail": bad}] if bad else [])


def _capture_financial(collector: dcm.DataCollector, target: dict[str, Any], report_type: str,
                       rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    captured: list[dict[str, Any]] = []

    class Response:
        def raise_for_status(self):
            return None

    old_post = dcm.httpx.post
    dcm.httpx.post = lambda url, json=None, **kwargs: (captured.append(json) or Response())
    try:
        collector._save_financial_data(
            target["stock_code"], target["year"], target["quarter"],
            bool(target["is_annual"]), pd.DataFrame(rows), report_type=report_type,
        )
    finally:
        dcm.httpx.post = old_post
    return captured[-1] if captured else None


def _existing_financial(conn, item: dict[str, Any]) -> tuple[Any, ...] | None:
    row = conn.execute(
        """
        SELECT id, revenue, operating_profit, net_income, total_assets,
               total_liabilities, total_equity, data_source
        FROM financial_data
        WHERE stock_code=? AND year=? AND quarter=?
          AND COALESCE(CAST(is_annual AS INTEGER), 0)=? AND COALESCE(report_type, 'CFS')=?
        ORDER BY id DESC LIMIT 1
        """,
        (item["stock_code"], item["year"], item["quarter"], int(item["is_annual"]), item["report_type"]),
    ).fetchone()
    return tuple(row) if row else None


def _corrections(item: dict[str, Any], existing: tuple[Any, ...], payload: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for index, field in enumerate(FINANCIAL_FIELDS, 1):
        before, after = _as_number(existing[index]), _as_number(payload.get(field))
        if after is not None and before != after:
            out.append({
                "table": "financial_data", "row_id": existing[0], "field": field,
                "before": before, "after": after, "op": "UPDATE",
                "stock_code": item["stock_code"], "year": item["year"],
                "quarter": item["quarter"], "report_type": item["report_type"],
                "source": "quarter_catchup_20261121",
                "as_of": item.get("rcept_dt") or datetime.now(timezone.utc).isoformat(),
                "rcept_no": item.get("rcept_no"),
                "verdict": "QUARTER_CATCHUP_EXISTING_ROW_REVIEW",
            })
    return out


def build_candidates(conn, targets: list[dict[str, Any]], raw: dict[tuple[str, int, int, str], list[dict[str, Any]]],
                     collector: dcm.DataCollector | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    collector = collector or dcm.DataCollector.__new__(dcm.DataCollector)
    collector.base_url = "http://capture"
    collector._record_collect_failure = lambda *args, **kwargs: None
    inserts: list[dict[str, Any]] = []
    corrections: list[dict[str, Any]] = []
    holds: list[dict[str, Any]] = []
    for target in targets:
        for fs in target.get("financial_review", target["financial_missing"]):
            key = (target["stock_code"], target["year"], target["quarter"], fs)
            rows = raw.get(key)
            if not rows:
                holds.append({**target, "report_type": fs, "reason": "raw_missing"})
                continue
            try:
                payload = _capture_financial(collector, target, fs, rows)
                if not payload:
                    holds.append({**target, "report_type": fs, "reason": "parser_no_payload"})
                    continue
                passed, reasons = financial_gates(conn, target, fs, rows, payload)
                if not passed:
                    holds.append({**target, "report_type": fs, "reasons": reasons})
                    continue
                item = {"table": "financial_data", "key": {**target, "report_type": fs}, "payload": payload,
                        "evidence": {"rcept_no": target.get("rcept_no"), "raw_path": str(_raw_path(target, fs))}}
                existing = _existing_financial(conn, {**target, "report_type": fs})
                if existing:
                    corrections.extend(_corrections({**target, "report_type": fs}, existing, payload))
                else:
                    inserts.append(item)
            except Exception as exc:
                holds.append({**target, "report_type": fs, "reason": "parser_error", "error": str(exc)[:300]})

        if not target["cashflow_missing"] and not target.get("cashflow_review"):
            continue
        # Separate-only filers return DART 013 for CFS; their cash flow comes from the OFS
        # statement (collect_one already prefers CFS and falls back to OFS).
        raw_map = {}
        for fs_div in ("CFS", "OFS"):
            fs_rows = raw.get((target["stock_code"], target["year"], target["quarter"], fs_div))
            if fs_rows:
                raw_map[(target["year"], target["quarter"], fs_div)] = pd.DataFrame(fs_rows)
        if not raw_map:
            holds.append({**target, "report_type": "CFS", "reason": "raw_missing_for_cashflow"})
            continue
        rows = raw.get((target["stock_code"], target["year"], target["quarter"], "CFS")) or \
            raw.get((target["stock_code"], target["year"], target["quarter"], "OFS"))
        try:
            captured = cashflow.collect_one(
                None, conn, target["stock_code"], years=10,
                target_periods={(target["year"], target["quarter"])}, capture=True, raw_rows=raw_map,
            )
            if not captured:
                holds.append({**target, "report_type": "CFS", "reason": "cashflow_parser_no_payload"})
                continue
            parsed = captured[0]
            passed, reasons = cashflow_gates(rows, parsed["values"])
            if not passed:
                holds.append({**target, "report_type": "CFS", "reasons": reasons})
                continue
            item = {"table": "cash_flow_data", "key": {**target, "report_type": parsed["report_type"]},
                    "values": parsed["values"], "source": "dart_fallback",
                    "evidence": {"rcept_no": target.get("rcept_no"), "raw_path": str(_raw_path(target, parsed["report_type"]))}}
            existing = conn.execute(
                """
                SELECT id, operating_cf, investing_cf, financing_cf, capex, cash_end, depreciation
                FROM cash_flow_data
                WHERE stock_code=? AND year=? AND quarter=? AND COALESCE(CAST(is_annual AS INTEGER), 0)=?
                  AND COALESCE(report_type, 'CFS')=?
                ORDER BY id DESC LIMIT 1
                """,
                (target["stock_code"], target["year"], target["quarter"], int(target["is_annual"]), parsed["report_type"]),
            ).fetchone()
            if existing:
                for index, field in enumerate(CASH_LEDGER_FIELDS, 1):
                    before, after = _as_number(existing[index]), _as_number(parsed["values"].get(field))
                    if after is not None and before != after:
                        corrections.append({"table": "cash_flow_data", "row_id": existing[0], "field": field,
                                            "before": before, "after": after, "op": "UPDATE", **item["key"],
                                            "source": "quarter_catchup_20261121",
                                            "as_of": target.get("rcept_dt") or datetime.now(timezone.utc).isoformat(),
                                            "rcept_no": item["evidence"]["rcept_no"],
                                            "raw_path": item["evidence"]["raw_path"],
                                            "evidence": dict(item["evidence"]),
                                            "verdict": "QUARTER_CATCHUP_EXISTING_ROW_REVIEW"})
            else:
                inserts.append(item)
        except Exception as exc:
            holds.append({**target, "report_type": "CFS", "reason": "cashflow_parser_error", "error": str(exc)[:300]})
    return inserts, corrections, holds


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is b
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return a == b


def readback_inserted(conn, inserted: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    mismatches = []
    for item in inserted:
        key = item["key"]
        if item["table"] == "financial_data":
            fields = FINANCIAL_FIELDS
            found = conn.execute(
                """
                SELECT revenue, operating_profit, net_income, total_assets,
                       total_liabilities, total_equity
                FROM financial_data WHERE stock_code=? AND year=? AND quarter=?
                  AND COALESCE(CAST(is_annual AS INTEGER), 0)=? AND COALESCE(report_type, 'CFS')=?
                ORDER BY id DESC LIMIT 1
                """,
                (key["stock_code"], key["year"], key["quarter"], int(key["is_annual"]), key["report_type"]),
            ).fetchone()
            expected = item["payload"]
        else:
            fields = CASH_LEDGER_FIELDS
            found = conn.execute(
                """
                SELECT operating_cf, investing_cf, financing_cf, capex, cash_end, depreciation
                FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=?
                  AND COALESCE(CAST(is_annual AS INTEGER), 0)=? AND COALESCE(report_type, 'CFS')=?
                ORDER BY id DESC LIMIT 1
                """,
                (key["stock_code"], key["year"], key["quarter"], int(key["is_annual"]), key["report_type"]),
            ).fetchone()
            expected = item["values"]
        actual = dict(zip(fields, tuple(found) if found else ())) if found else None
        diff = [field for field in fields if actual is None or not _same(actual.get(field), expected.get(field))]
        row = {"key": key, "fields": fields, "actual": actual, "diff": diff}
        rows.append(row)
        if diff:
            mismatches.append(row)
    return {"status": "ok" if not mismatches else "fail", "checked": len(rows), "rows": rows, "mismatches": mismatches}


def verify_field_keys(inserted: list[dict[str, Any]], verification: dict[str, Any]) -> dict[str, Any]:
    """Fail closed on missing verification rows or a returned mismatch status."""
    if not inserted:
        return {"status": "ok", "checked": 0, "rows": [], "reason": "no_inserted_keys"}
    expected = {json.dumps(item["key"], sort_keys=True, default=str) for item in inserted}
    returned = verification.get("rows") if isinstance(verification, dict) else None
    if not isinstance(returned, list):
        return {"status": "fail", "checked": 0, "rows": [], "reason": "verification_rows_missing"}
    seen = set()
    bad = []
    for row in returned:
        key = row.get("key") if isinstance(row, dict) else None
        encoded = json.dumps(key, sort_keys=True, default=str)
        seen.add(encoded)
        if row.get("status") not in ("ok", "confirmed"):
            bad.append({"key": key, "reason": row.get("status") or "verification_mismatch"})
        if row.get("diff"):
            bad.append({"key": key, "reason": "field_diff", "diff": row["diff"]})
    missing = sorted(expected - seen)
    if missing:
        bad.append({"reason": "verification_keys_missing", "keys": missing})
    return {"status": "ok" if not bad and len(returned) == len(expected) else "fail",
            "checked": len(returned), "rows": returned, "failures": bad}


def _write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _business_days_between(start: date, end: date) -> int:
    if end <= start:
        return 0
    return sum(1 for offset in range(1, (end - start).days + 1)
               if (start + timedelta(days=offset)).weekday() < 5)


def _stale_periodic_alerts(conn, targets: list[dict[str, Any]], held: list[dict[str, Any]]) -> list[dict[str, Any]]:
    held_keys = {(str(row.get("stock_code")), row.get("year"), row.get("quarter")) for row in held}
    alerts = []
    today = datetime.now().date()
    for target in targets:
        raw_date = str(target.get("rcept_dt") or "").replace("-", "")[:8]
        try:
            filed = datetime.strptime(raw_date, "%Y%m%d").date()
        except ValueError:
            continue
        if _business_days_between(filed, today) <= 1:
            continue
        key = (str(target["stock_code"]), target["year"], target["quarter"])
        if key in held_keys:
            continue
        missing = []
        for report_type in ("CFS", "OFS"):
            if not _existing_financial(conn, {**target, "report_type": report_type}):
                missing.append(f"financial_data:{report_type}")
        cf = conn.execute(
            """SELECT 1 FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=?
               AND COALESCE(CAST(is_annual AS INTEGER), 0)=? LIMIT 1""",
            (target["stock_code"], target["year"], target["quarter"], int(target["is_annual"])),
        ).fetchone()
        if not cf:
            missing.append("cash_flow_data:CFS")
        if missing:
            alerts.append({"stock_code": target["stock_code"], "rcept_no": target.get("rcept_no"),
                           "rcept_dt": target.get("rcept_dt"), "missing": missing})
    return alerts


def _corrections_document(rows: list[dict[str, Any]]) -> dict[str, Any]:
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    return {"candidates": rows, "summary": {"candidate_count": len(rows), "candidate_hash": digest},
            "notification": f"quarter_catchup: {len(rows)} correction cells pending three-step review"}


def _write_status(result: dict[str, Any]) -> dict[str, Any]:
    inserted = result.get("inserted") or []
    lags = []
    for item in inserted:
        raw_date = str(item.get("key", {}).get("rcept_dt") or item.get("rcept_dt") or "").replace("-", "")[:8]
        if not raw_date:
            continue
        try:
            lags.append(max(0, int((datetime.now() - datetime.strptime(raw_date, "%Y%m%d")).total_seconds() // 60)))
        except ValueError:
            continue
    status = {
        "status": result.get("status_code"),
        "last_run": datetime.now(timezone.utc).isoformat(),
        "filings_seen": len(result.get("targets") or []),
        "loaded": len(inserted),
        "held": len(result.get("holds") or []),
        "deferred": len(result.get("deferred") or []),
        "corrections_pending": len(result.get("corrections") or []),
        "max_lag_minutes": max(lags, default=0),
        "alert": result.get("alerts") or [],
        "exit_code": result.get("exit_code", 1),
        "held_rows": result.get("holds") or [],
    }
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    _write_json(STATUS_PATH, status)
    return status


def _write_daily_summary(result: dict[str, Any]) -> None:
    summary_path = DAILY_SUMMARY_DIR / f"daily_summary_{datetime.now().date().isoformat()}.json"
    _write_json(summary_path, {
        "run_id": result.get("run_id"),
        "notification": f"quarter_catchup: corrections={len(result.get('corrections') or [])}, deferred={len(result.get('deferred') or [])}",
        "corrections_pending": result.get("corrections") or [],
        "status": result.get("status") or {},
    })


INGEST_POST_ATTEMPTS = 3
INGEST_POST_TIMEOUT_SECONDS = 30
INGEST_RETRY_BACKOFF_SECONDS = (0.25, 0.5)
CATCHUP_LOCK_TIMEOUT_SECONDS = 10
CATCHUP_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS = 300
DEFAULT_TIME_BUDGET_SECONDS = 900
DEFAULT_DART_CALL_TIMEOUT_SECONDS = 45
RESUME_CURSOR_PATH = ROOT / "research_outputs" / "quarter_catchup" / "resume_cursor.json"


def _post_financial_insert_only(post: Callable[..., Any], payload: dict[str, Any]) -> str:
    """Post one financial row under the server-side insert-only contract.

    Returns ``"inserted"`` on success and ``"conflict"`` when another writer
    won the business key between planning and the POST.  A conflict is not an
    update: the caller turns it into a correction candidate.  All other
    failures remain fatal so a partial or ambiguous write cannot be reported as
    a successful catch-up.
    """
    response = post(
        "http://127.0.0.1:8000/api/ingest/fundamentals",
        json={**payload, "insert_only": True},
        timeout=INGEST_POST_TIMEOUT_SECONDS,
    )
    try:
        response.raise_for_status()
    except Exception:
        if getattr(response, "status_code", None) == 409:
            return "conflict"
        raise
    return "inserted"


def _post_financial_insert_only_with_retry(post: Callable[..., Any], payload: dict[str, Any], conn=None) -> str:
    """Retry only transport failures for one row; never retry an HTTP response."""
    for attempt in range(INGEST_POST_ATTEMPTS):
        try:
            if conn is not None:
                conn.commit()
            return _post_financial_insert_only(post, payload)
        except (httpx.TimeoutException, httpx.NetworkError):
            if attempt + 1 == INGEST_POST_ATTEMPTS:
                raise
            time.sleep(INGEST_RETRY_BACKOFF_SECONDS[attempt])
    raise AssertionError("unreachable")


def _recent_held_codes(days: int) -> set[str]:
    codes: set[str] = set()
    for offset in range(max(0, int(days))):
        path = DAILY_SUMMARY_DIR / f"daily_summary_{(datetime.now().date() - timedelta(days=offset)).isoformat()}.json"
        if not path.exists():
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            for row in doc.get("status", {}).get("held_rows", []) or []:
                if row.get("stock_code"):
                    codes.add(str(row["stock_code"]))
        except (OSError, ValueError, TypeError):
            continue
    return codes


def _load_processed_rcepts() -> dict[str, str]:
    try:
        value = json.loads(PROCESSED_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _resume_scope(*, rcept_dates, stock_codes, include_existing) -> str:
    value = {"rcept_dates": sorted(str(x) for x in (rcept_dates or [])),
             "stock_codes": sorted(str(x) for x in (stock_codes or [])),
             "include_existing": bool(include_existing)}
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _load_resume_cursor(path: str | Path | None, scope: str) -> int:
    if path is None:
        path = RESUME_CURSOR_PATH
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
        return max(0, int(value.get(scope, {}).get("next_index", 0)))
    except (OSError, ValueError, TypeError, AttributeError):
        return 0


def _write_resume_cursor(path: str | Path | None, scope: str, next_index: int, total: int) -> None:
    if path is None:
        path = RESUME_CURSOR_PATH
    path = Path(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError, TypeError):
        value = {}
    value[scope] = {"next_index": max(0, int(next_index)), "total": int(total),
                    "updated_at": datetime.now(timezone.utc).isoformat()}
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(path, value)


def _clear_resume_cursor(path: str | Path | None, scope: str) -> None:
    if path is None:
        path = RESUME_CURSOR_PATH
    path = Path(path)
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return
    if scope in value:
        value.pop(scope, None)
        _write_json(path, value)


def _mark_processed_rcepts(targets: list[dict[str, Any]]) -> None:
    processed = _load_processed_rcepts()
    now = datetime.now(timezone.utc).isoformat()
    for target in targets:
        if target.get("rcept_no"):
            processed[str(target["rcept_no"])] = now
    # Keep the file bounded while retaining enough history for the event loop.
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    retained = {}
    for key, stamp in processed.items():
        try:
            if datetime.fromisoformat(stamp) >= cutoff:
                retained[key] = stamp
        except ValueError:
            continue
    PROCESSED_PATH.parent.mkdir(parents=True, exist_ok=True)
    _write_json(PROCESSED_PATH, retained)


def _mark_readback_confirmed_rcepts(targets: list[dict[str, Any]], inserted: list[dict[str, Any]],
                                    readback: dict[str, Any], verified: dict[str, Any]) -> None:
    """Mark only receipts with a confirmed financial_data insert."""
    if readback.get("status") != "ok" or verified.get("status") != "ok":
        return
    confirmed_keys = {
        json.dumps(row.get("key"), sort_keys=True, default=str)
        for row in readback.get("rows", [])
        if row.get("status") == "confirmed" and not row.get("diff")
    }
    receipts = {
        str(item["key"]["rcept_no"])
        for item in inserted
        if item.get("table") == "financial_data"
        and item.get("key", {}).get("rcept_no")
        and json.dumps(item.get("key"), sort_keys=True, default=str) in confirmed_keys
    }
    _mark_processed_rcepts([target for target in targets if str(target.get("rcept_no")) in receipts])


@contextmanager
def catchup_lock(lock_path: str | Path | None = None):
    path = Path(lock_path if lock_path is not None else LOCK_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise CatchupLockBusy(str(path)) from exc
        yield handle
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _run_catchup_unlocked(conn, *, apply: bool = False, approval_ref: str | None = None,
                output_dir: str | Path | None = None, reader=None,
                collector: dcm.DataCollector | None = None,
                post: Callable[..., Any] | None = None,
                run_id: str | None = None, stock_codes: list[str] | None = None,
                rcept_dates: list[str] | None = None, include_existing: bool = False,
                retry_days: int = 0, time_budget_seconds: float | None = None,
                dart_call_timeout_seconds: float | None = None,
                resume_cursor_path: str | Path | None = None) -> dict[str, Any]:
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(output_dir) if output_dir else ROOT / "research_outputs" / "quarter_catchup" / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {"run_id": run_id, "apply": apply, "approval_ref": approval_ref,
                              "db_writes": 0, "exit_code": 0, "status_code": "completed"}
    if apply and approval_ref != APPROVAL_REF:
        result.update({"exit_code": 1, "error": "approval_ref_required"})
        for name, value in (("plan.json", {}), ("inserted.json", []), ("corrections.json", _corrections_document([])), ("holds.json", []), ("verify.json", result)):
            _write_json(out_dir / name, value)
        result["status"] = _write_status(result)
        _write_daily_summary(result)
        return result
    if retry_days and not rcept_dates:
        retry_codes = _recent_held_codes(retry_days)
        result["retry_codes"] = sorted(retry_codes)
        # The 06:10 safety sweep remains a full missing-row sweep; these codes
        # are explicitly recorded so the three-day retry contract is auditable.
        if stock_codes:
            stock_codes = sorted(set(stock_codes) | retry_codes)
    if not stock_codes and not rcept_dates and not include_existing:
        # Keep the narrow call shape compatible with existing offline fakes.
        targets = select_targets(conn)
    else:
        targets = select_targets(conn, stock_codes=stock_codes, rcept_dates=rcept_dates,
                                 include_existing=include_existing)
    if rcept_dates and include_existing:
        processed = _load_processed_rcepts()
        targets = [target for target in targets if str(target.get("rcept_no")) not in processed]
    resume_scope = _resume_scope(rcept_dates=rcept_dates, stock_codes=stock_codes,
                                 include_existing=include_existing)
    resume_index = _load_resume_cursor(resume_cursor_path, resume_scope) if time_budget_seconds is not None else 0
    if resume_index >= len(targets):
        _clear_resume_cursor(resume_cursor_path, resume_scope)
        resume_index = 0
    if resume_index:
        result["resume_from_index"] = resume_index
        targets = targets[resume_index:]
    result["targets"] = targets
    deadline = (time.monotonic() + float(time_budget_seconds)
                if time_budget_seconds is not None else None)
    # End the read transaction before the (possibly long) DART fetch: PostgreSQL's
    # idle_in_transaction_session_timeout (5 min) otherwise closes the connection
    # mid-run ("the connection is closed", plan run 2026-11-22 01:10).
    # commit (not rollback) so a caller's pending work on the same connection is kept.
    if hasattr(conn, "commit"):
        conn.commit()
    try:
        try:
            reader = reader or RotatingOpenDartReader(quota_keys=["KEY1", "KEY2", "KEY3", "KEY4"])
        except Exception as exc:
            # Building the reader calls DART (corp-code list); an exhausted quota surfaces here as
            # ValueError({'status': '020'}) before fetch_raw, and used to end the run as run_error.
            if is_quota_error(exc) or "020" in str(exc):
                raise QuotaStopped(str(exc), raw={}, holds=[], deferred=[
                    {**t, "report_type": fs, "reason": "dart_quota_deferred"} for t in targets for fs in ("CFS", "OFS")
                ]) from exc
            raise
        if include_existing:
            if deadline is None and dart_call_timeout_seconds is None:
                raw, raw_holds = fetch_raw(reader, targets, force_refresh=True)
            else:
                raw, raw_holds = fetch_raw(
                    reader, targets, force_refresh=True, deadline=deadline,
                    call_timeout_seconds=dart_call_timeout_seconds,
                )
        else:
            # Keep the two-argument call shape for the ordinary safety sweep
            # and its offline fakes.
            if deadline is None and dart_call_timeout_seconds is None:
                raw, raw_holds = fetch_raw(reader, targets)
            else:
                raw, raw_holds = fetch_raw(reader, targets, deadline=deadline,
                                           call_timeout_seconds=dart_call_timeout_seconds)
        inserts, corrections, holds = build_candidates(conn, targets, raw, collector=collector)
        holds = raw_holds + holds
    except CatchupBudgetStopped as exc:
        inserts, corrections, raw = [], [], exc.raw
        completed = len(exc.completed)
        completed_targets = targets[:completed]
        if raw:
            inserts, corrections, holds = build_candidates(conn, completed_targets, raw, collector=collector)
            holds = list(exc.holds) + holds
        else:
            holds = list(exc.holds)
        result["deferred"] = list(exc.deferred)
        result["budget_stopped"] = True
        result["status_code"] = "partial_budget"
        result["partial_success"] = True
        result["exit_code"] = 0
        result["resume_next_index"] = (resume_index + completed)
    except QuotaStopped as exc:
        inserts, corrections, raw = [], [], exc.raw
        holds = list(exc.holds) + [{"reason": "dart_quota_exhausted", "error": str(exc)}]
        result["deferred"] = list(exc.deferred)
        result["quota_stopped"] = True
        result["status_code"] = "quota_deferred"
        result["alerts"] = [{"reason": "dart_quota_exhausted", "error": str(exc)[:500]}]
        # Quota is an expected operational deferral.  The partial raw/hold/deferred
        # state is written below and the scheduler should retry it on the next run.
        result["exit_code"] = 0
    result["plan"] = {"targets": targets, "raw_keys": [list(k) for k in raw], "candidate_count": len(inserts),
                       "read_only": not apply}
    result["corrections"] = corrections
    result["holds"] = holds
    result.setdefault("deferred", [])
    inserted: list[dict[str, Any]] = []
    if apply and not result.get("quota_stopped"):
        post = post or dcm.httpx.post
        for item in inserts:
            if deadline is not None and time.monotonic() >= deadline:
                result["budget_stopped"] = True
                result["partial_success"] = True
                result["status_code"] = "partial_budget"
                result["resume_next_index"] = resume_index
                result["deferred"].append({"reason": "time_budget_deferred",
                                            "candidate_count": len(inserts) - len(inserted)})
                break
            key = item["key"]
            if item["table"] == "financial_data":
                if _existing_financial(conn, key):
                    corrections.extend(_corrections(key, _existing_financial(conn, key), item["payload"]))
                    continue
                try:
                    # Candidate validation performs reads on this connection. End
                    # that transaction before localhost ingest: the API may need
                    # locks that this catch-up must never retain while waiting.
                    outcome = _post_financial_insert_only_with_retry(post, item["payload"], conn)
                except (httpx.TimeoutException, httpx.NetworkError) as exc:
                    holds.append({**key, "reason": "http_timeout", "error": str(exc)[:300]})
                    continue
                except Exception as exc:
                    # A bad filing or an API-side validation error must not discard
                    # the candidates already processed.  Record it as a hold and
                    # continue; only an uncaught run-level failure is fatal.
                    holds.append({**key, "reason": "ingest_error", "error": str(exc)[:500]})
                    continue
                if outcome == "conflict":
                    existing = _existing_financial(conn, key)
                    if existing:
                        corrections.extend(_corrections(key, existing, item["payload"]))
                    else:
                        corrections.append({
                            "table": "financial_data", "field": "__row__",
                            "before": None, "after": item["payload"], "op": "UPDATE",
                            **key, "source": "quarter_catchup_20261121",
                            "rcept_no": key.get("rcept_no"),
                            "verdict": "QUARTER_CATCHUP_INSERT_ONLY_CONFLICT",
                        })
                    continue
            else:
                # Keep every network boundary transaction-free, including when a
                # cash-flow item follows a financial read or insert.
                conn.commit()
                n = cashflow._upsert_cashflow_row(
                    conn, key["stock_code"], key["year"], key["quarter"],
                    bool(key["is_annual"]), item["values"], item["source"],
                    report_type=key["report_type"], insert_only=True,
                )
                if not n:
                    continue
            inserted.append(item)
        conn.commit()
        result["db_writes"] = len(inserted)
        result["inserted"] = inserted
        # The commit above closes the write transaction; readback therefore
        # starts as a separate, short-lived transaction.
        readback = readback_inserted(conn, inserted)
        field_verification = {
            "status": "ok" if readback["status"] == "ok" else "fail",
            "rows": [{"key": row["key"], "status": "confirmed" if not row["diff"] else "mismatch",
                      "diff": row["diff"]} for row in readback["rows"]],
        }
        verified = verify_field_keys(inserted, field_verification)
        result["verify"] = {"readback": readback, "field_verification": verified}
        if readback["status"] != "ok" or verified["status"] != "ok":
            result["exit_code"] = 1
    else:
        result["inserted"] = []
        result["verify"] = {"status": "not_run", "reason": "quota_deferred" if result.get("quota_stopped") else "dry_run"}
    if time_budget_seconds is not None:
        if result.get("budget_stopped"):
            _write_resume_cursor(resume_cursor_path, resume_scope,
                                  int(result.get("resume_next_index", resume_index)),
                                  resume_index + len(targets))
        else:
            _clear_resume_cursor(resume_cursor_path, resume_scope)
    # Holds and deferrals are part of a successful, resumable catch-up.  They are
    # surfaced in status.json/alerts; non-zero is reserved for crashes or failed
    # post-run verification.
    # Stale-filing alerts belong to the sweep, not to the 20-minute event runs, and cover only
    # the latest two reported periods filed in the last ALERT_WINDOW_DAYS. The old scope (100
    # periods) swept every periodic report since 2021 (38,014 alerts on 2026-11-22), so every tick
    # exited 1. Codes held by any run in the last 3 days are known holds, not silent gaps.
    if rcept_dates:
        alert_targets = []
    else:
        try:
            alert_targets = select_targets(conn, latest_periods=2, stock_codes=stock_codes)
        except TypeError:
            alert_targets = targets
        cutoff = (datetime.now().date() - timedelta(days=ALERT_WINDOW_DAYS)).strftime("%Y%m%d")
        alert_targets = [t for t in alert_targets if str(t.get("rcept_dt") or "").replace("-", "")[:8] >= cutoff]
    recent_held = _recent_held_codes(3)
    held_for_alert = list(holds) + [
        {"stock_code": t["stock_code"], "year": t["year"], "quarter": t["quarter"]}
        for t in alert_targets if str(t["stock_code"]) in recent_held
    ]
    stale_alerts = _stale_periodic_alerts(conn, alert_targets, held_for_alert)
    result.setdefault("alerts", []).extend(stale_alerts)
    if rcept_dates and include_existing and not result.get("quota_stopped"):
        _mark_readback_confirmed_rcepts(targets, inserted, result.get("verify", {}).get("readback", {}),
                                        result.get("verify", {}).get("field_verification", {}))
    _write_json(out_dir / "plan.json", result["plan"])
    _write_json(out_dir / "inserted.json", result["inserted"])
    _write_json(out_dir / "corrections.json", _corrections_document(result["corrections"]))
    _write_json(out_dir / "holds.json", result["holds"])
    _write_json(out_dir / "verify.json", result["verify"])
    result["status"] = _write_status(result)
    _write_daily_summary(result)
    return result


def run_catchup(conn, *, apply: bool = False, approval_ref: str | None = None,
                output_dir: str | Path | None = None, reader=None,
                collector: dcm.DataCollector | None = None,
                post: Callable[..., Any] | None = None,
                run_id: str | None = None, stock_codes: list[str] | None = None,
                rcept_dates: list[str] | None = None, include_existing: bool = False,
                lock_path: str | Path | None = None, retry_days: int = 0,
                time_budget_seconds: float | None = None,
                dart_call_timeout_seconds: float | None = None,
                resume_cursor_path: str | Path | None = None) -> dict[str, Any]:
    """Run one guarded catch-up; event refreshes and the safety sweep share this lock."""
    try:
        with catchup_lock(lock_path):
            return _run_catchup_unlocked(
                conn, apply=apply, approval_ref=approval_ref, output_dir=output_dir,
                reader=reader, collector=collector, post=post, run_id=run_id,
                stock_codes=stock_codes, rcept_dates=rcept_dates, include_existing=include_existing,
                retry_days=retry_days, time_budget_seconds=time_budget_seconds,
                dart_call_timeout_seconds=dart_call_timeout_seconds,
                resume_cursor_path=resume_cursor_path,
            )
    except CatchupLockBusy as exc:
        run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        result = {"run_id": run_id, "apply": apply, "approval_ref": approval_ref,
                  "db_writes": 0, "exit_code": 0, "status_code": "skipped_locked",
                  "deferred": [{"reason": "lock_busy", "error": str(exc)}],
                  "targets": [], "holds": [], "corrections": [], "inserted": [],
                  "verify": {"status": "not_run", "reason": "lock_busy"}}
        result["status"] = _write_status(result)
        _write_daily_summary(result)
        return result
    except Exception as exc:
        result = {
            "run_id": run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
            "apply": apply, "approval_ref": approval_ref, "db_writes": 0,
            "exit_code": 1, "deferred": [], "targets": [], "holds": [],
            "corrections": [], "inserted": [], "alerts": [{"reason": "run_error", "error": str(exc)[:500]}],
        }
        result["status"] = _write_status(result)
        _write_daily_summary(result)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--approval-ref")
    parser.add_argument("--run-id")
    parser.add_argument("--codes", nargs="*", help="restrict the event run to listed stock codes")
    parser.add_argument("--event-date", action="append", dest="event_dates",
                        help="restrict disclosure selection to YYYY-MM-DD/ YYYYMMDD")
    parser.add_argument("--include-existing", action="store_true",
                        help="review existing rows for amendment/new-report corrections")
    parser.add_argument("--retry-days", type=int, default=0,
                        help="include codes held/failed in the last N daily summaries")
    parser.add_argument("--time-budget-seconds", type=float, default=DEFAULT_TIME_BUDGET_SECONDS,
                        help="graceful per-run budget; unfinished filings resume next run")
    parser.add_argument("--dart-call-timeout-seconds", type=float, default=DEFAULT_DART_CALL_TIMEOUT_SECONDS,
                        help="maximum wall time for one DART statement call")
    parser.add_argument("--resume-cursor-path", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    output_dir = ROOT / "research_outputs" / "quarter_catchup" / (args.run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    conn = connect_primary_db(
        timeout=60,
        lock_timeout=CATCHUP_LOCK_TIMEOUT_SECONDS,
        idle_in_transaction_session_timeout=CATCHUP_IDLE_IN_TRANSACTION_TIMEOUT_SECONDS,
    )
    try:
        result = run_catchup(conn, apply=args.apply, approval_ref=args.approval_ref,
                             output_dir=output_dir, run_id=args.run_id,
                             stock_codes=args.codes, rcept_dates=args.event_dates,
                             include_existing=args.include_existing, retry_days=args.retry_days,
                             time_budget_seconds=args.time_budget_seconds,
                             dart_call_timeout_seconds=args.dart_call_timeout_seconds,
                             resume_cursor_path=args.resume_cursor_path)
    finally:
        conn.close()
    print(json.dumps({k: result.get(k) for k in (
        "run_id", "exit_code", "db_writes", "quota_stopped", "budget_stopped",
        "resume_next_index", "deferred", "error",
    )}, ensure_ascii=False))
    return int(result.get("exit_code", 1))


if __name__ == "__main__":
    raise SystemExit(main())
