import sqlite3
import os
import json
from pathlib import Path
import logging
import fin_truth
from datetime import datetime
from typing import Dict, Tuple, Any

DB_PATH = "/Volumes/Realtek_NVME/stock_dashboard/runtime/stock.db"
logger = logging.getLogger(__name__)
_FX_CODES = None
_FX_FALLBACK_CODES = {"900070","900100","900110","900120","900140","900250","900260","900270","900290","900310","900340","950160","950170","950190","950200","950210","950220","950230","950240","950250","950260","950270","950280","008700"}

def fnguide_gate_enabled() -> bool:
    return os.environ.get("FNGUIDE_WRITE_GATE", "0") == "1"

def canonical_write_enabled() -> bool:
    """Canonical writes are frozen by default; set CANONICAL_WRITE=1 to resume."""
    return os.environ.get("CANONICAL_WRITE", "0") == "1"

def record_fnguide_reject(path, payload, field, raw_value, reason, *, row_values=None):
    out = Path(__file__).resolve().parent / "research_outputs" / f"fnguide_gate_rejects_{datetime.now():%Y%m%d}.jsonl"
    out.parent.mkdir(exist_ok=True)
    rec = {"path": path, "stock_code": payload.get("stock_code"), "year": payload.get("year"),
           "quarter": payload.get("quarter"), "report_type": payload.get("report_type"),
           "field": field, "value": payload.get(field), "dart_raw_value": raw_value,
           "reason": reason}
    if row_values is not None: rec["row_values"] = row_values
    with out.open("a", encoding="utf-8") as f: f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

def _fx_codes(conn):
    global _FX_CODES
    if _FX_CODES is None:
        try:
            _FX_CODES = {str(r[0]) for r in conn.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
        except Exception as exc:
            logger.warning("FX write-gate cache unavailable; using conservative fallback and retrying: %s", exc)
            return None
    return _FX_CODES


def ensure_canonical_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
    CREATE TABLE IF NOT EXISTS write_gate_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      gate_ts TEXT NOT NULL,
      table_name TEXT NOT NULL,
      stock_code TEXT NOT NULL,
      year INTEGER,
      quarter INTEGER,
      is_annual INTEGER,
      report_type TEXT,
      level TEXT NOT NULL,
      reason_code TEXT NOT NULL,
      message TEXT,
      payload_json TEXT
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS canonical_financial_data (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      stock_code TEXT NOT NULL,
      year INTEGER NOT NULL,
      quarter INTEGER NOT NULL,
      is_annual INTEGER NOT NULL,
      report_type TEXT NOT NULL DEFAULT 'CFS',
      revenue REAL,
      operating_profit REAL,
      gross_profit REAL,
      cost_of_sales REAL,
      pretax_income REAL,
      tax_expense REAL,
      discontinued_ops_income REAL,
      interest_expense REAL,
      net_income REAL,
      total_assets REAL,
      total_liabilities REAL,
      total_equity REAL,
      capital_stock REAL,
      eps REAL,
      bps REAL,
      dps REAL,
      roe REAL,
      data_source TEXT,
      source_row_id INTEGER,
      rule_version TEXT NOT NULL DEFAULT 'wg_v1',
      decision_reason TEXT,
      quality_score REAL,
      updated_at TEXT NOT NULL,
      UNIQUE(stock_code, year, quarter, is_annual, report_type)
    )
    """)

    conn.execute("""
    CREATE TABLE IF NOT EXISTS canonical_cashflow_data (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      stock_code TEXT NOT NULL,
      year INTEGER NOT NULL,
      quarter INTEGER NOT NULL,
      is_annual INTEGER NOT NULL,
      report_type TEXT NOT NULL DEFAULT 'CFS',
      operating_cf REAL,
      investing_cf REAL,
      financing_cf REAL,
      capex REAL,
      cash_end REAL,
      depreciation REAL,
      operating_cf_q REAL,
      investing_cf_q REAL,
      financing_cf_q REAL,
      capex_q REAL,
      value_type TEXT,
      data_source TEXT,
      source_row_id INTEGER,
      rule_version TEXT NOT NULL DEFAULT 'wg_v1',
      decision_reason TEXT,
      quality_score REAL,
      updated_at TEXT NOT NULL,
      UNIQUE(stock_code, year, quarter, is_annual, report_type)
    )
    """)

    conn.execute("CREATE INDEX IF NOT EXISTS idx_canon_fin_code_yq ON canonical_financial_data(stock_code, year DESC, quarter DESC, report_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_canon_cf_code_yq ON canonical_cashflow_data(stock_code, year DESC, quarter DESC, report_type)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_wg_log_code_ts ON write_gate_log(stock_code, gate_ts DESC)")


def _log(conn: sqlite3.Connection, table_name: str, p: Dict[str, Any], level: str, code: str, msg: str) -> None:
    conn.execute(
        """
        INSERT INTO write_gate_log
        (gate_ts, table_name, stock_code, year, quarter, is_annual, report_type, level, reason_code, message, payload_json)
        VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            datetime.now().isoformat(timespec="seconds"),
            table_name,
            str(p.get("stock_code") or ""),
            p.get("year"),
            p.get("quarter"),
            1 if p.get("is_annual") else 0,
            str(p.get("report_type") or "CFS"),
            level,
            code,
            msg,
            str(p),
        ),
    )


def gate_financial_row(conn: sqlite3.Connection, p: Dict[str, Any], *, enforce_fnguide: bool = False) -> Tuple[bool, Dict[str, Any], str]:
    q = dict(p)
    fx = _fx_codes(conn) or _FX_FALLBACK_CODES
    source = str(q.get("data_source") or "").lower()
    if enforce_fnguide and "fnguide" in source:
        unit = str(q.get("source_unit") or q.get("unit") or "").lower()
        try:
            fields = ("revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity")
            for field in fields:
                if q.get(field) is None:
                    continue
                raw = fin_truth.fin_norm.raw(
                    str(q.get("stock_code")), int(q.get("year")),
                    0 if q.get("is_annual") or q.get("quarter") in (0, 4) else int(q.get("quarter")),
                    str(q.get("report_type") or "CFS"), field)
                if raw is not None:
                    _log(conn, "financial_data", q, "warn", "FNGUIDE_DART_RAW_PRESENT", f"DART 원문 존재 칸의 FnGuide 덮어쓰기 차단: {field}")
                    record_fnguide_reject("data_write_gate", q, field, raw, "FNGUIDE_DART_RAW_PRESENT", row_values=q)
                    return False, q, "FNGUIDE_DART_RAW_PRESENT"
            if unit in {"억원", "억", "eok", "100m_krw", "100million_krw"}:
                q["data_source"] = (str(q.get("data_source") or "fnguide") + "+fnguide_eok")
        except Exception as exc:
            _log(conn, "financial_data", q, "critical", "FNGUIDE_RAW_CHECK_ERROR", str(exc))
            return False, q, "FNGUIDE_RAW_CHECK_ERROR"
    if str(q.get("stock_code")) in fx and "dart" in str(q.get("data_source") or "").lower():
        if "+fx_" not in str(q.get("data_source") or "").lower():
            _log(conn, "financial_data", q, "warn", "FX_DART_RAW_BLOCKED", "외화 종목 DART 원문 쓰기 차단")
            return False, q, "FX_DART_RAW_BLOCKED"
    canonical_fields = (
        "revenue", "operating_profit", "net_income", "total_assets",
        "total_liabilities", "total_equity", "capital_stock", "eps",
        "bps", "dps", "roe",
    )
    if all(q.get(field) is None for field in canonical_fields):
        _log(conn, "financial_data", q, "critical", "EMPTY_FINANCIAL_ROW", "표준화 가능한 재무 지표가 모두 누락")
        return False, q, "EMPTY_FINANCIAL_ROW"

    revenue = q.get("revenue")
    operating_profit = q.get("operating_profit")

    # Revenue is a top-line flow for a whole reporting period. A negative value
    # here is an extraction/sign-mapping error, not a value that downstream
    # valuation calculations can safely consume.
    if revenue is not None:
        try:
            revenue_f = float(revenue)
        except (TypeError, ValueError):
            _log(conn, "financial_data", q, "critical", "REVENUE_CAST_ERROR", "매출 숫자 캐스팅 실패")
            return False, q, "REVENUE_CAST_ERROR"
        if revenue_f < 0:
            _log(conn, "financial_data", q, "critical", "NEGATIVE_REVENUE", f"매출 음수 차단: {revenue_f}")
            return False, q, "NEGATIVE_REVENUE"
        if operating_profit is not None and revenue_f > 0:
            try:
                operating_profit_f = float(operating_profit)
            except (TypeError, ValueError):
                _log(conn, "financial_data", q, "critical", "OPERATING_PROFIT_CAST_ERROR", "영업이익 숫자 캐스팅 실패")
                return False, q, "OPERATING_PROFIT_CAST_ERROR"
            # A small tolerance permits reporting-unit rounding, while catching
            # swapped or incorrectly scaled income-statement fields.
            if operating_profit_f > revenue_f * 1.05:
                _log(conn, "financial_data", q, "critical", "OPERATING_PROFIT_EXCEEDS_REVENUE", f"영업이익/매출 비정상: {operating_profit_f}/{revenue_f}")
                return False, q, "OPERATING_PROFIT_EXCEEDS_REVENUE"

    ta = q.get("total_assets")
    tl = q.get("total_liabilities")
    te = q.get("total_equity")

    # 분기 B/S 핵심 불변식 강제
    if ta is not None and tl is not None:
        try:
            ta_f = float(ta)
            tl_f = float(tl)
            if te is None:
                q["total_equity"] = ta_f - tl_f
                _log(conn, "financial_data", q, "warn", "FILL_EQUITY_FROM_A_L", "total_equity 누락 보정")
            else:
                te_f = float(te)
                diff = ta_f - tl_f - te_f
                tol = max(abs(ta_f) * 0.01, 5e8)
                if abs(diff) > tol:
                    scale = max(abs(ta_f), 1.0)
                    # Capital-impaired filers (equity < 0, liabilities > assets) legitimately have
                    # liabilities within 3% of assets; "repairing" them overwrote raw values
                    # (288980 2026Q3 CFS). Copy errors keep the 3% window otherwise.
                    capital_impaired = te_f < 0 and tl_f > ta_f
                    liabilities_match_assets = abs(tl_f - ta_f) / scale < 0.03 and not capital_impaired
                    equity_match_assets = abs(te_f - ta_f) / scale < 0.03
                    # FINANCIAL_STATEMENTS.md §2-1: 연결(CFS) total_equity는 지배주주 귀속 자본이다.
                    # 따라서 자산 - 부채 - 지배자본 = 비지배지분일 수 있으며, 이 경우 항등식 위반으로
                    # 보정하거나 차단하면 정상 CFS 행이 canonical에서 누락된다.
                    if (
                        q.get("report_type") == "CFS"
                        and diff > 0
                        # REVIEW_PLAN §45: 상한은 '지배자본 ≥ 전체 자본(자산−부채)의 5%'. 'diff ≤ 지배자본'은 비지배지분이
                        # 지배지분보다 큰 지주사(예: CJ 2023 비지배 12.4조 > 지배 5.5조, FnGuide 자본총계·지배 일치)를 막았다.
                        # 단위 오류(지배자본이 1/1000로 들어옴 → 0.1%)는 여전히 막는다.
                        and (
                            (te_f > 0 and te_f >= (ta_f - tl_f) * 0.05)
                            # 자본잠식: 전체 자본·지배자본 모두 음수여도 비지배지분(diff>0)은 정상(011810 2025 FnGuide 일치)
                            or (te_f < 0 and ta_f - tl_f < 0)
                        )
                        and not liabilities_match_assets
                        and not equity_match_assets
                    ):
                        _log(conn, "financial_data", q, "info", "ALLOW_CFS_PARENT_EQUITY_NCI", f"CFS 지배주주 자본 기준으로 비지배지분 허용 diff={diff}")
                    elif (
                        q.get("report_type") == "CFS"
                        and diff < 0
                        # Deficit non-controlling interest: parent equity exceeds total equity
                        # (assets - liabilities). Allowed while
                        # total equity is at least 20% of parent equity (2026Q3 worst genuine case
                        # 037370: 0.32); a unit error (parent x1000) or a wrong line falls far below.
                        and te_f > 0
                        and ta_f - tl_f >= te_f * 0.2
                        and not liabilities_match_assets
                        and not equity_match_assets
                    ):
                        _log(conn, "financial_data", q, "info", "ALLOW_CFS_PARENT_EQUITY_NEG_NCI", f"CFS 지배주주 자본 > 전체 자본(음수 비지배지분) 허용 diff={diff}")
                    elif liabilities_match_assets and not equity_match_assets and abs(te_f) > scale * 0.03:
                        q["total_liabilities"] = ta_f - te_f
                        _log(conn, "financial_data", q, "warn", "FIX_LIABILITY_TOTAL_MATCH", f"부채총계가 자산총계로 오매칭 diff={diff}")
                    elif equity_match_assets and not liabilities_match_assets and abs(tl_f) > scale * 0.03:
                        q["total_equity"] = ta_f - tl_f
                        _log(conn, "financial_data", q, "warn", "FIX_EQUITY_TOTAL_MATCH", f"자본총계가 자산총계로 오매칭 diff={diff}")
                    else:
                        _log(conn, "financial_data", q, "critical", "BS_IDENTITY_AMBIGUOUS", f"근거 없는 항등식 보정 차단 diff={diff}")
                        return False, q, "BS_IDENTITY_AMBIGUOUS"
        except Exception:
            _log(conn, "financial_data", q, "critical", "CAST_ERROR", "B/S 숫자 캐스팅 실패")
            return False, q, "CAST_ERROR"

    return True, q, "OK"


def gate_cashflow_row(conn: sqlite3.Connection, p: Dict[str, Any], *, enforce_fnguide: bool = False,
                      write_audit: bool = True) -> Tuple[bool, Dict[str, Any], str]:
    """Validate one cash-flow row before a write.

    ``write_audit=False`` keeps dry-run callers read-only: rejection records and
    gate-log rows are suppressed, while every validation decision is unchanged.
    """
    q = dict(p)
    fx = _fx_codes(conn) or _FX_FALLBACK_CODES
    source = str(q.get("data_source") or "").lower()
    if enforce_fnguide and "fnguide" in source:
        # FnGuide CF values are normalized to KRW before reaching the ledger.
        # A tiny non-zero value paired with an eok declaration is a raw-unit
        # leak (for example 1 instead of 100,000,000) and must fail closed.
        unit = str(q.get("source_unit") or q.get("unit") or "").lower()
        if unit in {"억원", "억", "eok", "100m_krw", "100million_krw"}:
            for field in ("operating_cf", "investing_cf", "financing_cf", "capex", "cash_end", "depreciation"):
                value = q.get(field)
                if value not in (None, 0):
                    try:
                        if abs(float(value)) < 10_000:
                            if write_audit:
                                _log(conn, "cash_flow_data", q, "critical", "FNGUIDE_CF_UNIT_ERROR", f"FnGuide 현금흐름 원단위 누출: {field}={value}")
                                record_fnguide_reject("data_write_gate", q, field, None, "FNGUIDE_CF_UNIT_ERROR", row_values=q)
                            return False, q, "FNGUIDE_CF_UNIT_ERROR"
                    except (TypeError, ValueError):
                        if write_audit:
                            _log(conn, "cash_flow_data", q, "critical", "FNGUIDE_CF_CAST_ERROR", f"현금흐름 숫자 캐스팅 실패: {field}")
                            record_fnguide_reject("data_write_gate", q, field, None, "FNGUIDE_CF_CAST_ERROR", row_values=q)
                        return False, q, "FNGUIDE_CF_CAST_ERROR"
        existing_source = q.get("existing_data_source")
        if existing_source:
            try:
                from write_protection import protected
                if protected({"data_source": existing_source}):
                    if write_audit:
                        _log(conn, "cash_flow_data", q, "warn", "PROTECTED_FROM_OVERRIDE", "보호표식 현금흐름 칸 덮어쓰기 차단")
                        record_fnguide_reject("data_write_gate", q, "row", None, "PROTECTED_FROM_OVERRIDE", row_values=q)
                    return False, q, "PROTECTED_FROM_OVERRIDE"
            except Exception as exc:
                if write_audit:
                    _log(conn, "cash_flow_data", q, "critical", "PROTECTION_CHECK_ERROR", str(exc))
                return False, q, "PROTECTION_CHECK_ERROR"
    if str(q.get("stock_code")) in fx and "dart" in str(q.get("data_source") or "").lower():
        try:
            for field in ("operating_cf", "investing_cf", "financing_cf"):
                if q.get(field) is not None:
                    fin_truth.guard_fx_write(q["stock_code"], q.get("year"), q.get("quarter"), q.get("report_type") or "CFS", field, q[field], mode="strict")
        except Exception as exc:
            if write_audit:
                _log(conn, "cash_flow_data", q, "warn", "FX_DART_RAW_BLOCKED", f"외화 DART 원문/미검증 쓰기 차단: {exc}")
            return False, q, "FX_DART_RAW_BLOCKED"
    quarter = int(q.get("quarter") or 0)

    # Q1 누적=분기순값 강제 보정
    if quarter == 1:
        m = [
            ("operating_cf", "operating_cf_q"),
            ("investing_cf", "investing_cf_q"),
            ("financing_cf", "financing_cf_q"),
            ("capex", "capex_q"),
        ]
        for src, dst in m:
            if q.get(src) is not None and q.get(dst) is None:
                q[dst] = q.get(src)
                if write_audit:
                    _log(conn, "cash_flow_data", q, "info", "FILL_Q1_Q_FIELD", f"{dst} 보정")

    return True, q, "OK"


def authorize_cashflow_apply(conn: sqlite3.Connection, *, path: str, apply: bool,
                             approval_ref: str | None, payload: Dict[str, Any] | None = None,
                             write_audit: bool = True) -> Tuple[bool, str]:
    """Fail-closed entrypoint boundary shared by the remaining C writers.

    Dry-run never needs an approval.  A write requires a non-empty external
    approval reference and, when a cash-flow ``payload`` is supplied, the same
    ``gate_cashflow_row`` checks used by the recurring writers.
    """
    if not apply:
        return True, "DRY_RUN"
    ref = str(approval_ref or "").strip()
    if not ref:
        return False, f"APPROVAL_REQUIRED:{path}"
    if payload is not None:
        ok, _fixed, reason = gate_cashflow_row(conn, payload, write_audit=write_audit)
        return ok, reason
    return True, "APPROVED"


def upsert_canonical_financial(conn: sqlite3.Connection, p: Dict[str, Any], source_row_id: int | None = None,
                               decision_reason: str = "write_gate", quality_score: float | None = None) -> None:
    if not canonical_write_enabled():
        logger.info("[canonical-freeze] skip financial stock=%s year=%s quarter=%s", p.get("stock_code"), p.get("year"), p.get("quarter"))
        return
    ts = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO canonical_financial_data
        (stock_code,year,quarter,is_annual,report_type,revenue,operating_profit,gross_profit,cost_of_sales,pretax_income,tax_expense,discontinued_ops_income,interest_expense,net_income,total_assets,total_liabilities,total_equity,
         capital_stock,eps,bps,dps,roe,data_source,source_row_id,rule_version,decision_reason,quality_score,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(stock_code,year,quarter,is_annual,report_type) DO UPDATE SET
          revenue=excluded.revenue,
          operating_profit=excluded.operating_profit,
          gross_profit=excluded.gross_profit,
          cost_of_sales=excluded.cost_of_sales,
          pretax_income=excluded.pretax_income,
          tax_expense=excluded.tax_expense,
          discontinued_ops_income=excluded.discontinued_ops_income,
          interest_expense=excluded.interest_expense,
          net_income=excluded.net_income,
          total_assets=excluded.total_assets,
          total_liabilities=excluded.total_liabilities,
          total_equity=excluded.total_equity,
          capital_stock=excluded.capital_stock,
          eps=excluded.eps,
          bps=excluded.bps,
          dps=excluded.dps,
          roe=excluded.roe,
          data_source=excluded.data_source,
          source_row_id=excluded.source_row_id,
          rule_version=excluded.rule_version,
          decision_reason=excluded.decision_reason,
          quality_score=excluded.quality_score,
          updated_at=excluded.updated_at
        """,
        (
            p.get("stock_code"), p.get("year"), p.get("quarter"), 1 if p.get("is_annual") else 0, p.get("report_type") or "CFS",
            p.get("revenue"), p.get("operating_profit"), p.get("gross_profit"), p.get("cost_of_sales"), p.get("pretax_income"), p.get("tax_expense"), p.get("discontinued_ops_income"), p.get("interest_expense"), p.get("net_income"), p.get("total_assets"), p.get("total_liabilities"), p.get("total_equity"),
            p.get("capital_stock"), p.get("eps"), p.get("bps"), p.get("dps"), p.get("roe"), p.get("data_source"), source_row_id,
            "wg_v1", decision_reason, quality_score, ts,
        ),
    )


def upsert_canonical_cashflow(conn: sqlite3.Connection, p: Dict[str, Any], source_row_id: int | None = None,
                              decision_reason: str = "write_gate", quality_score: float | None = None) -> None:
    if not canonical_write_enabled():
        logger.info("[canonical-freeze] skip cashflow stock=%s year=%s quarter=%s", p.get("stock_code"), p.get("year"), p.get("quarter"))
        return
    ts = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO canonical_cashflow_data
        (stock_code,year,quarter,is_annual,report_type,operating_cf,investing_cf,financing_cf,capex,cash_end,depreciation,
         operating_cf_q,investing_cf_q,financing_cf_q,capex_q,value_type,data_source,source_row_id,rule_version,decision_reason,quality_score,updated_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(stock_code,year,quarter,is_annual,report_type) DO UPDATE SET
          operating_cf=excluded.operating_cf,
          investing_cf=excluded.investing_cf,
          financing_cf=excluded.financing_cf,
          capex=excluded.capex,
          cash_end=excluded.cash_end,
          depreciation=excluded.depreciation,
          operating_cf_q=excluded.operating_cf_q,
          investing_cf_q=excluded.investing_cf_q,
          financing_cf_q=excluded.financing_cf_q,
          capex_q=excluded.capex_q,
          value_type=excluded.value_type,
          data_source=excluded.data_source,
          source_row_id=excluded.source_row_id,
          rule_version=excluded.rule_version,
          decision_reason=excluded.decision_reason,
          quality_score=excluded.quality_score,
          updated_at=excluded.updated_at
        """,
        (
            p.get("stock_code"), p.get("year"), p.get("quarter"), 1 if p.get("is_annual") else 0, p.get("report_type") or "CFS",
            p.get("operating_cf"), p.get("investing_cf"), p.get("financing_cf"), p.get("capex"), p.get("cash_end"), p.get("depreciation"),
            p.get("operating_cf_q"), p.get("investing_cf_q"), p.get("financing_cf_q"), p.get("capex_q"), p.get("value_type"),
            p.get("data_source"), source_row_id, "wg_v1", decision_reason, quality_score, ts,
        ),
    )
