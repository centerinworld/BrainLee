#!/usr/bin/env python3
"""현행 기준(FINANCIAL_STATEMENTS.md §2-2) 필드 단위 확정 상태 테이블 `financial_field_verification` 재구축(2026-10-03).

Codex 보강 의견 §9-1-3('필드 단위 확정 상태 스키마화')·§9-1-2('품질 라벨 fail-closed')의 근거 테이블.
외부 값은 '실제로 FnGuide에서 받은 값'만 쓴다:
  1) FnGuide wcomp 원문(data_raw/fnguide_wcomp, fetch_fnguide_raw_20261003.py) — 연결·별도, 연간·분기, 백만원 정밀도
  2) 원문이 없는 종목·기간은 financial_source_snapshot 중 wcomp URL 행(연간, 2026-08 이후) — 구 comp 캡처는 파싱 오류가 많아 제외
  3) 네이버(naver_financial, 연결 매출·영업이익)는 보조 확인
상태: 확정(3소스) / 확정(2소스) / 원인 조사 / 미확인(DB 없음). 외부 값이 없는 필드는 행을 만들지 않는다(= 미확인).
허용오차: DB vs FnGuide 확정은 원화 종목 **절대 200만원**(`close_fg`), 외화 종목은 사용자 결정 2026-11-07에 따라 `max(200만원, |FnGuide|×0.5%)`(`close_fx_fnguide_05`). 네이버(억 단위) 보조 비교만 기존 `close`를 유지한다. 순이익·자본은 연결=지배주주, 별도=전체(§2-1). 기준 버전 basis_version='FS-2026-10-03'.
매 실행마다 전체 교체(run_id 기록). 읽기는 main.py /api/dashboard/data-quality.
"""
import collections
import argparse
import csv
import gzip
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASELINE_KEYS = ROOT / "research_outputs" / "baseline_keys_B20261009.csv"
SNAPSHOT_DIR = ROOT / "research_outputs" / "field_verif_snapshots"
UNRESOLVED_KEYS_DIR = ROOT / "research_outputs"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "review"))
from compare_db_vs_fnguide_raw_20261003 import RAW, parse_code, snapshot_fiscal_key  # noqa: E402
from db_compat import connect_primary_db  # noqa: E402
import fin_truth  # noqa: E402
from ledger_reader import read_cashflow_rows, read_financial_rows  # noqa: E402
from kpi_display_coverage import displayed_field_coverage, summarize_coverage, rows_from_connection, classify_all_diff_cells, worst_unresolved, dart_confirmed_coverage, fold_dart_extended_coverage, load_unverifiable_dart_013, DART_EXTENDED_FIELDS, _identity, _source_index, _candidates_for, match_cell  # noqa: E402

BASIS = "FS-2026-10-03"
FIELDS = ["revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity",
          "operating_cf", "investing_cf", "financing_cf", "capex", "depreciation", "depreciation_amortization"]
ABS = {"capex", "depreciation", "depreciation_amortization"}
DDL = """CREATE TABLE IF NOT EXISTS financial_field_verification (
    stock_code TEXT NOT NULL, year INTEGER NOT NULL, quarter INTEGER NOT NULL, report_type TEXT NOT NULL, field TEXT NOT NULL,
    db_value DOUBLE PRECISION, fnguide_value DOUBLE PRECISION, naver_value DOUBLE PRECISION,
    status TEXT NOT NULL, cause TEXT, fnguide_source TEXT, fnguide_fetched TEXT,
    basis_version TEXT NOT NULL, verified_at TEXT NOT NULL, run_id TEXT NOT NULL,
    PRIMARY KEY (stock_code, year, quarter, report_type, field))"""
HISTORY_DDL = """CREATE TABLE IF NOT EXISTS financial_field_verification_history (
    stock_code TEXT NOT NULL, year INTEGER NOT NULL, quarter INTEGER NOT NULL, report_type TEXT NOT NULL, field TEXT NOT NULL,
    db_value DOUBLE PRECISION, fnguide_value DOUBLE PRECISION, naver_value DOUBLE PRECISION,
    status TEXT NOT NULL, cause TEXT, fnguide_source TEXT, fnguide_fetched TEXT,
    basis_version TEXT NOT NULL, verified_at TEXT NOT NULL, run_id TEXT NOT NULL,
    PRIMARY KEY (run_id, stock_code, year, quarter, report_type, field))"""
MEASUREMENT_WRITE_TABLES = frozenset({
    "financial_field_verification", "financial_field_verification_history",
    "data_quality_metrics_daily", "financial_field_exception",
})
HISTORY_KEY_INDEX = "financial_field_verification_history_key_latest_idx"
HISTORY_LATEST_INDEX = "financial_field_verification_history_latest_run_idx"
KPI_SCOPE = "일반·고정분모"
KPI_DECISION_NOTE = "2026-11-06 사용자 결정: D&A는 FnGuide 직접값 정책으로 독립 KPI에서 분리하고 Open Item으로 별도 보고한다. 기존 측정행은 수정하지 않는다."
OFS_CFS_OUT_OF_SCOPE_NOTE = "정책: OFS 셀은 같은 종목·기간에 CFS가 있으면 KPI 분모에서 제외하고 별도 out_of_scope로 집계한다(데이터 삭제·예외 등록 없음)."
UNVERIFIABLE_REASON_CODES = frozenset({
    "UNVERIFIABLE_DART_013",
    "UNVERIFIABLE_FOREIGN_UNIT",
    "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED",
    "UNVERIFIABLE_FX_BASIS",
    "UNVERIFIABLE_SOURCE_INCONSISTENT",
})
UNVERIFIABLE_DDL = """CREATE TABLE financial_field_unverifiable (
    id BIGSERIAL PRIMARY KEY, stock_code TEXT NOT NULL, year INTEGER NOT NULL, quarter INTEGER NOT NULL,
    report_type TEXT NOT NULL, field TEXT NOT NULL, reason_code TEXT NOT NULL,
    evidence JSONB NOT NULL, approved_basis TEXT NOT NULL, approval_ref TEXT NOT NULL,
    run_id TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (stock_code, year, quarter, report_type, field),
    CHECK (reason_code IN ('UNVERIFIABLE_DART_013',
                          'UNVERIFIABLE_FOREIGN_UNIT',
                          'UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED',
                          'UNVERIFIABLE_FX_BASIS',
                          'UNVERIFIABLE_SOURCE_INCONSISTENT'))
)"""
KPI_AREAS = {"손익·재무상태": {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"},
             "현금흐름": {"operating_cf", "investing_cf", "financing_cf"}, "CapEx": {"capex"},
             "감가상각": {"depreciation", "depreciation_amortization"}}


def _dart_013_raw_response_ok(evidence):
    """Require a readable JSON/GZ response whose payload is DART status 013."""
    path_value = next((evidence.get(k) for k in
                       ("raw_response_path", "raw_path", "response_path")
                       if evidence.get(k)), None)
    if not path_value:
        return False
    path = Path(str(path_value))
    if path.suffix not in {".json", ".gz"} and not str(path).endswith(".json.gz"):
        return False
    try:
        opener = gzip.open if str(path).endswith(".gz") else open
        with opener(path, "rt", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (OSError, ValueError, TypeError, gzip.BadGzipFile):
        return False
    return isinstance(payload, dict) and str(payload.get("status")) == "013"


class UnverifiableCells(dict):
    """Loaded ledger cells plus the visible legacy-013 compatibility count."""
    def __init__(self, *args, legacy_013_without_raw_response=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.legacy_013_without_raw_response = legacy_013_without_raw_response


def validate_unverifiable_evidence(reason_code, evidence):
    """Fail closed: every reason has mandatory, non-null evidence fields."""
    required = {
        "UNVERIFIABLE_DART_013": ("queried_at", "endpoint", "response_code", "other_report_type_absent"),
        "UNVERIFIABLE_FOREIGN_UNIT": ("raw_path", "currency", "unit"),
        "UNVERIFIABLE_ACCOUNT_NOT_DISCLOSED": ("raw_file", "rcept_no", "account_list"),
        "UNVERIFIABLE_FX_BASIS": ("raw_path", "rcept_no", "currency", "raw_amount", "policy_fx", "policy_value", "db_value", "fnguide_value", "methods_tested"),
        "UNVERIFIABLE_SOURCE_INCONSISTENT": ("raw_paths", "rcept_nos", "period_values", "inconsistency_type", "correction_filing_check", "db_value", "fnguide_value"),
    }
    if reason_code not in UNVERIFIABLE_REASON_CODES or not isinstance(evidence, dict):
        return False
    if reason_code == "UNVERIFIABLE_DART_013" and not _dart_013_raw_response_ok(evidence):
        return False
    if reason_code != "UNVERIFIABLE_SOURCE_INCONSISTENT":
        # db_state is not a cross-reason escape hatch: other reason contracts
        # retain their original required-field semantics.
        if "db_state" in evidence:
            return False
        return all(evidence.get(k) not in (None, "", []) for k in required[reason_code])
    # The legacy 3-field contract is only for evidence that predates db_state.
    # Once the key is present, its value is a closed enum; unknown values must
    # not fall through to the legacy numeric-db_value path.
    if "db_state" not in evidence:
        return all(evidence.get(k) not in (None, "", []) for k in required[reason_code])
    state = evidence["db_state"]
    if state == "NULL":
        if evidence.get("db_value") is not None:
            return False
        row_id = evidence.get("db_row_id")
        if not isinstance(row_id, int) or isinstance(row_id, bool) or row_id <= 0:
            return False
        base = [k for k in required[reason_code] if k != "db_value"]
        return all(evidence.get(k) not in (None, "", []) for k in base)
    if state == "VALUE":
        value = evidence.get("db_value")
        if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        base = [k for k in required[reason_code] if k != "db_value"]
        return all(evidence.get(k) not in (None, "", []) for k in base)
    return False


def _validate_source_inconsistent_row(conn, key, evidence):
    """Validate the ledger row only for the explicit NULL evidence contract."""
    if evidence.get("db_state") != "NULL":
        return
    row_id = evidence["db_row_id"]
    stock_code, year, quarter, report_type, field = key
    # SOURCE_INCONSISTENT NULL evidence currently supports CapEx only.  The
    # KPI reads annual CapEx from capex and quarterly CapEx from capex_q.
    # Reject other fields rather than guessing a *_q mapping.
    if field != "capex":
        raise RuntimeError(f"INVALID_UNVERIFIABLE_EVIDENCE:UNSUPPORTED_NULL_FIELD:{key}")
    is_annual = int(quarter) == 0
    value_column = "capex" if is_annual else "capex_q"
    table = "cash_flow_data"
    row = conn.execute(
        f"SELECT stock_code,year,quarter,report_type,is_annual,{value_column} FROM {table} WHERE id=%s",
        (row_id,),
    ).fetchone()
    if (row is None or tuple(row[:4]) != tuple(key[:4]) or
            bool(row[4]) is not is_annual or row[5] is not None):
        raise RuntimeError(f"INVALID_UNVERIFIABLE_EVIDENCE:DB_ROW_MISMATCH:{key}:{row_id}")


def classify_unverifiable_cell(reason_code, evidence):
    """Return a registered reason only when the evidence contract is complete."""
    return reason_code if validate_unverifiable_evidence(reason_code, evidence) else None


def load_unverifiable_cells(conn):
    """Read the optional post-consensus table; never creates or registers rows."""
    try:
        exists = conn.execute("""SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema='public' AND table_name='financial_field_unverifiable')""").fetchone()[0]
    except Exception as exc:
        conn.rollback()
        raise RuntimeError(f"UNVERIFIABLE_TABLE_CHECK_FAILED: {exc}") from exc
    if not exists:
        return {}
    result = UnverifiableCells()
    legacy_cutoff = datetime(2026, 11, 24)
    for r in conn.execute("""SELECT stock_code,year,quarter,report_type,field,reason_code,evidence,created_at
                            FROM financial_field_unverifiable""").fetchall():
        evidence = r[6] if isinstance(r[6], dict) else json.loads(r[6] or "{}")
        # Older test doubles and pre-cutoff query adapters may not expose the
        # timestamp; those rows retain the strict contract unless dated.
        created_at = r[7] if len(r) > 7 else None
        is_legacy_013 = (r[5] == "UNVERIFIABLE_DART_013" and created_at is not None and
                         (created_at.replace(tzinfo=None) if hasattr(created_at, "replace") else created_at) < legacy_cutoff)
        if is_legacy_013 and not _dart_013_raw_response_ok(evidence):
            result.legacy_013_without_raw_response += 1
        elif not validate_unverifiable_evidence(r[5], evidence):
            raise RuntimeError(f"INVALID_UNVERIFIABLE_EVIDENCE:{r[:6]}")
        _validate_source_inconsistent_row(conn, tuple(r[:5]), evidence)
        result[tuple(r[:5])] = r[5]
    return result


def kpi_metric_areas():
    """Names written from the next run onward; D&A is explicitly separate."""
    independent = set().union(KPI_AREAS["손익·재무상태"], KPI_AREAS["현금흐름"], KPI_AREAS["CapEx"])
    return {
        "독립 합계": independent,
        "손익·재무상태": KPI_AREAS["손익·재무상태"],
        "현금흐름": KPI_AREAS["현금흐름"],
        "CapEx": KPI_AREAS["CapEx"],
        "D&A(분리·Open Item)": KPI_AREAS["감가상각"],
        "전체(참고)": independent | KPI_AREAS["감가상각"],
    }


def summarize_kpi_scope(rows, areas, exceptions, unverifiable=None, unknown_codes=None):
    """Summarize one KPI scope without writing measurement tables."""
    legacy_013 = getattr(unverifiable, "legacy_013_without_raw_response", 0)
    unverifiable = set(unverifiable or {})
    unknown_codes = set(unknown_codes or {})
    summary = {}
    for area, fields in areas.items():
        candidates = [r for r in rows if r[4] in fields and r[8] != "해당 없음"]
        candidates, out_of_scope = _metric_scope_rows(candidates)
        unverifiable_count = sum(tuple(r[:5]) in unverifiable for r in candidates)
        sub = [r for r in candidates if tuple(r[:5]) not in unverifiable]
        confirmed = sum(r[8].startswith("확정") for r in sub)
        investigating = sum(r[8].startswith("원인") for r in sub)
        missing = sum(r[8].startswith("미확인") for r in sub)
        explained = sum(
            exceptions.get(tuple(r[:5])) not in (None, "NOT_APPLICABLE")
            for r in sub if not r[8].startswith("확정")
        )
        actual_remaining = len(sub) - confirmed - explained
        summary[area] = {
            "total_cells": len(sub),
            "confirmed": confirmed,
            "investigating": investigating,
            "db_missing": missing,
            "explained_exception": explained,
            "unverifiable": unverifiable_count,
            "unknown_settlement_month": sum(r[0] in unknown_codes for r in candidates),
            "actual_remaining": actual_remaining,
            "confirm_rate_all": round(100 * confirmed / len(sub), 4) if sub else None,
            "precision_rate": round(100 * confirmed / (confirmed + investigating), 4)
            if confirmed + investigating else None,
            "legacy_013_without_raw_response": legacy_013,
            "out_of_scope_ofs_cfs": out_of_scope,
        }
    return summary


def _metric_scope_rows(rows):
    """Apply the OFS/CFS denominator policy and return rows plus excluded count."""
    cfs_periods = {(r[0], r[1], r[2]) for r in rows if r[3] == "CFS"}
    excluded_ids = {id(r) for r in rows if r[3] == "OFS" and (r[0], r[1], r[2]) in cfs_periods}
    return [r for r in rows if id(r) not in excluded_ids], len(excluded_ids)


def fixed_expected_unresolved(rows, exceptions, unverifiable=None, unknown_codes=None):
    """Return fixed-denominator counts using the export's canonical area names."""
    summary = summarize_kpi_scope(
        rows, KPI_AREAS, exceptions, unverifiable, unknown_codes
    )
    return {area: summary[area]["actual_remaining"] for area in KPI_AREAS}


def fiscal_scope_sets(conn):
    """Return (reit, nondec, unknown) without treating NULL as December."""
    month_rows = conn.execute(
        "SELECT stock_code, config_value FROM stock_collection_config "
        "WHERE config_key='fs_quirk:fiscal_month'"
    ).fetchall()
    months = {}
    for code, value in month_rows:
        try:
            months[str(code)] = int(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            months[str(code)] = None
    universe = {str(r[0]) for r in conn.execute("SELECT stock_code FROM stock_universe").fetchall()}
    unknown = {code for code in universe if code not in months or months[code] is None}
    nondec = {code for code, month in months.items() if month is not None and month != 12}
    reit = {r[0] for r in conn.execute("""SELECT stock_code FROM stock_collection_config
        WHERE (config_key='fs_quirk:fiscal_period' AND config_value LIKE 'REIT%%')
        OR (config_key='entity_category' AND config_value='reit')
        UNION SELECT stock_code FROM stock_universe WHERE stock_name LIKE '%%리츠%%'""").fetchall()}
    return reit, nondec, unknown

def write_unresolved_keys(run_id, rows, excluded_codes, baseline, *, expected=None,
                          scope=None, unverifiable=None, metric_summary=None):
    """Persist the exact requested KPI scope after exception overlays."""
    scope = scope or KPI_SCOPE
    scope_rows = [r for r in rows if r[0] not in excluded_codes]
    if scope == "일반·고정분모":
        scope_rows = [r for r in scope_rows if tuple(r[:5]) in baseline]
    elif scope not in {"일반·전체", "전체(리츠 포함)"}:
        raise ValueError(f"unsupported_kpi_scope:{scope}")
    unverifiable = set(unverifiable or {})
    payload = {"run_id": run_id, "kpi_scope": scope, "areas": {}, "summary": {}}
    for area, fields in KPI_AREAS.items():
        candidates = [r for r in scope_rows if r[4] in fields and r[8] != "해당 없음"]
        candidates, _ = _metric_scope_rows(candidates)
        keys = []
        counts = {"actual_remaining": 0, "explained_exception": 0, "unverifiable": 0}
        for r in candidates:
            key = tuple(r[:5])
            if r[8].startswith("확정"):
                continue
            if key in unverifiable:
                status = "unverifiable"
            else:
                reason = (metric_summary or {}).get(key)
                if reason not in (None, "NOT_APPLICABLE"):
                    status = "explained_exception"
                else:
                    status = "actual_remaining"
            counts[status] += 1
            keys.append({
             "stock_code": r[0], "year": r[1], "quarter": r[2], "report_type": r[3], "field": r[4],
             "status": status, "db_value": r[5], "fnguide_value": r[6], "naver_value": r[7]
            })
        actual_remaining = counts["actual_remaining"]
        payload["areas"][area] = {"unresolved_count": actual_remaining, "status_counts": counts,
                                   "actual_remaining": actual_remaining, "keys": keys}
        payload["summary"][area] = {"actual_remaining": actual_remaining,
                                     "status_counts": counts.copy()}
    if expected is not None:
        for area, count in expected.items():
            if payload["areas"].get(area, {}).get("actual_remaining") != count:
                raise RuntimeError(f"UNRESOLVED_KEY_COUNT_MISMATCH:{area}:{payload['areas'].get(area, {}).get('actual_remaining')}!={count}")
    out_scope = re.sub(r"[^0-9A-Za-z가-힣_-]+", "_", scope).strip("_") or "scope"
    out = UNRESOLVED_KEYS_DIR / f"kpi_unresolved_keys_{run_id}_{out_scope}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1, default=str))
    return out

def measurement_execute(conn, sql, params=()):
    """Allow writes only to measurement tables; ledger/source tables are read-only here."""
    text = " ".join(str(sql).split())
    for pattern in (r"(?:CREATE TABLE IF NOT EXISTS|ALTER TABLE|INSERT INTO|DELETE FROM)\s+([A-Za-z_][A-Za-z0-9_]*)",):
        for table in re.findall(pattern, text, flags=re.IGNORECASE):
            if table.lower() not in MEASUREMENT_WRITE_TABLES:
                raise RuntimeError(f"MEASUREMENT_WRITE_SCOPE_VIOLATION:{table}")
    return conn.execute(sql, params)

def measurement_executemany(conn, sql, rows):
    text = " ".join(str(sql).split())
    m = re.search(r"INSERT INTO\s+([A-Za-z_][A-Za-z0-9_]*)", text, flags=re.IGNORECASE)
    if not m or m.group(1).lower() not in MEASUREMENT_WRITE_TABLES:
        raise RuntimeError(f"MEASUREMENT_WRITE_SCOPE_VIOLATION:{m.group(1) if m else 'unknown'}")
    return conn.executemany(sql, rows)


def close(a, b):
    """네이버(억 단위 반올림) 보조 비교용 — 기존 허용오차."""
    return a is not None and b is not None and abs(a - b) <= max(2e6, abs(b) * 0.005)


def close_fx_fnguide_05(a, b):
    """Foreign DB-vs-FnGuide gate: max(2m KRW, 0.5% of FnGuide)."""
    return a is not None and b is not None and abs(a - b) <= max(2e6, abs(b) * 0.005)


def snapshot_conflicts_with_raw(snapshot_value, raw_value, tolerance=2_000_000):
    """Fail closed when a later snapshot disagrees with an earlier raw period key.

    A snapshot has no independent period-level provenance in older rows.  If the
    same key was previously verified from a wcomp raw file, silently replacing
    that value with a newer snapshot is unsafe (the 030960 Q1/Q2 regression).
    """
    if snapshot_value is None or raw_value is None:
        return False
    return abs(float(snapshot_value) - float(raw_value)) > max(tolerance, abs(float(raw_value)) * 0.005)


def snapshot_provenance(raw_data_json):
    """Read collector provenance; missing metadata fails closed."""
    try:
        payload = json.loads(raw_data_json or "{}")
    except (TypeError, ValueError):
        return {}
    value = payload.get("_provenance")
    return value if isinstance(value, dict) else {}


def close_fg(a, b):
    """DB vs FnGuide(wcomp 백만원) 확정 판정 — 절대 200만원(D-7 사용자 승인 2026-10-09). 이전 max(200만원, 0.5%)는 억 단위 반올림값을 '확정'으로 통과시켰다."""
    return a is not None and b is not None and abs(a - b) <= 2e6

def prelisting_or_delisted_na(conn, code, year):
    """Return an NA reason only for approved pre-listing/delisted raw absence."""
    if conn.execute("SELECT 1 FROM price_history WHERE stock_code=? AND date >= ? AND date < ? AND close>0 LIMIT 1",
                    (str(code), f"{int(year)}-01-01", f"{int(year)+1}-01-01")).fetchone():
        return None
    folder = ROOT.parent / "data_raw" / "dart_fnltt" / str(code)
    if folder.exists():
        has_year = any(p.name.startswith(f"{int(year)}_") for p in folder.glob(f"{int(year)}_*.json.gz"))
    else:
        has_year = False
    if has_year:
        return None
    hist = conn.execute("SELECT effective_from,effective_to,is_tradable FROM security_master_history WHERE stock_code=? ORDER BY effective_from", (str(code),)).fetchall()
    if hist:
        first = str(hist[0][0])[:10]
        if first and first > f"{int(year)}-12-31":
            return f"PRELISTING_BEFORE_{first}"
        if all((r[2] in (0, False) or r[1]) for r in hist) and folder.exists() is False:
            return "DELISTED_RAW_FOLDER_MISSING"
    return None

def prelisting_or_delisted_na_without_price_guard(conn, code, year):
    """Legacy comparison only: classification based on listing history/raw folder."""
    folder = ROOT.parent / "data_raw" / "dart_fnltt" / str(code)
    has_year = folder.exists() and any(p.name.startswith(f"{int(year)}_") for p in folder.glob(f"{int(year)}_*.json.gz"))
    if has_year:
        return None
    hist = conn.execute("SELECT effective_from,effective_to,is_tradable FROM security_master_history WHERE stock_code=? ORDER BY effective_from", (str(code),)).fetchall()
    if hist:
        first = str(hist[0][0])[:10]
        if first and first > f"{int(year)}-12-31":
            return f"PRELISTING_BEFORE_{first}"
        if all((r[2] in (0, False) or r[1]) for r in hist) and not folder.exists():
            return "DELISTED_RAW_FOLDER_MISSING"
    return None

FNGUIDE_DA_SOURCE_MARKERS = ("fnguide_direct_da",)


def quarterly_da_values(conn):
    """Quarterly D&A (3-month) stored on financial_data quarterly rows, in ledger_reader order.

    Rows whose data_source says the D&A came straight from FnGuide are skipped: measuring
    FnGuide against itself is circular (policy 11-06/11-15). Skipped keys stay 'DB 없음'.
    """
    out = {}
    for r in conn.execute(
        "SELECT stock_code, year, quarter, report_type, depreciation_amortization, COALESCE(data_source, '') "
        "FROM financial_data WHERE is_annual=false AND quarter BETWEEN 1 AND 4 AND year>=2022 "
        "ORDER BY stock_code, year, quarter, CASE WHEN report_type='CFS' THEN 0 ELSE 1 END, id DESC"
    ).fetchall():
        k = (r[0], r[1], r[2], r[3])
        if k in out:
            continue
        out[k] = None if any(m in r[5] for m in FNGUIDE_DA_SOURCE_MARKERS) else r[4]
    return out


def ledger_db_values(conn):
    """Build KPI inputs from ledger_reader's dashboard selection order."""
    db = {}
    for r in read_financial_rows(conn):
        if r[2] < 2022:
            continue
        # Annual quarter 0/4 copies are one API period; quarterly Q4 remains Q4.
        k = (r[1], r[2], 0 if r[4] else r[3], r[5])
        base = dict(zip(FIELDS[:6] + ["depreciation_amortization"], r[6:13]))
        if not r[4]:
            base.pop("depreciation_amortization")
        db.setdefault(k, base)
    for r in read_cashflow_rows(conn):
        if r[2] < 2022 or r[3] is None:
            continue
        k = (r[1], r[2], 0 if r[4] else r[3], r[5])
        if k not in db:
            db[k] = {}
        if "operating_cf" not in db[k]:
            db[k].update(dict(zip(["operating_cf", "investing_cf", "financing_cf", "capex", "depreciation"], r[6:11])))
            db[k].update(dict(zip(["operating_cf_q", "investing_cf_q", "financing_cf_q", "capex_q", "depreciation_q"], r[11:16])))
    return db


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fx-fnguide-match", action="store_true",
                        help="foreign cells: FnGuide 0.5%%/2m match before the existing FX 1%% rule")
    parser.add_argument("--dry-run", action="store_true",
                        help="read-only measurement; do not rebuild verification tables or write metrics")
    parser.add_argument("--run-id", default=None,
                        help="run id for a dry-run report; defaults to a timestamp")
    parser.add_argument("--kpi-scope", default="일반·전체",
                        choices=("일반·전체", "일반·고정분모"),
                        help="dry-run KPI scope; fixed baseline excludes reits and non-baseline cells")
    parser.add_argument("--na-prelisting", dest="na_prelisting", action="store_true",
                        help="mark only approved pre-listing/delisted raw-absence cells as 해당 없음")
    parser.add_argument("--no-na-prelisting", dest="na_prelisting", action="store_false",
                        help="disable 해당 없음 classification")
    parser.add_argument("--coverage-report", metavar="PATH",
                        help="write displayed-field coverage JSON and exit read-only")
    parser.add_argument("--coverage-input", metavar="PATH",
                        help="fixture JSON with rows/source_rows for coverage-report")
    parser.add_argument("--unverifiable-dart-013", metavar="PATH",
                        help="checked-in CSV of displayed cells blocked by DART status 013/corp-code-missing files")
    parser.add_argument("--dart-tier", action="store_true",
                        help="include the opt-in retained-DART confirmation tier")
    parser.add_argument("--classification-csv", metavar="PATH",
                        help="write every candidate differ with its KPICOVER4 class")
    parser.set_defaults(na_prelisting=True)
    args = parser.parse_args()
    # This command rebuilds only the measurement tables below; source/ledger data
    # is queried but never written. measurement_execute enforces that boundary.
    # Coverage and dry-run modes are read-only.  The default (daily KPI) mode
    # writes the measurement tables, so its connection must NOT be read-only:
    # KPICOVER4 (2026-11-30) made every mode read-only and the daily job failed
    # with "cannot execute CREATE TABLE in a read-only transaction" from 11-30.
    # measurement_execute still restricts writes to MEASUREMENT_WRITE_TABLES.
    conn = connect_primary_db(timeout=900, readonly=bool(args.coverage_report or args.dry_run))
    conn.execute("SET statement_timeout='900s'")
    if args.coverage_report or args.dry_run:
        # read-only modes run long raw-DART Python work between queries; the server's
        # idle_in_transaction_session_timeout killed the session (KPIREST 12-07).
        conn.execute("SET idle_in_transaction_session_timeout='0'")
        # commit so the SETs survive the rollback() after the raw phase (a rollback undoes SETs made in its transaction)
        _commit = getattr(conn, "commit", None)
        if _commit:
            _commit()
    if args.coverage_report:
        if args.coverage_input:
            fixture = json.loads(Path(args.coverage_input).read_text(encoding="utf-8"))
            display_rows, source_rows = fixture["rows"], fixture.get("source_rows", [])
        else:
            display_rows, source_rows, share_history = rows_from_connection(conn)
            conn.rollback()
        if args.coverage_input:
            share_history = fixture.get("share_history", [])
        exception_keys = set()
        if not args.coverage_input:
            exception_keys = {tuple(r) for r in conn.execute(
                "SELECT stock_code, year, quarter, report_type, field FROM financial_field_exception WHERE reason_code IS NOT NULL AND reason_code <> 'NOT_APPLICABLE'"
            ).fetchall()}
        unv013_keys = load_unverifiable_dart_013(args.unverifiable_dart_013)
        period_rows = displayed_field_coverage(display_rows, source_rows, exception_keys=exception_keys, share_history=share_history,
                                                unverifiable_dart_013_keys=unv013_keys)
        report = summarize_coverage(period_rows)
        if args.dart_tier:
            report["dart_confirmed"] = dart_confirmed_coverage(display_rows, source_rows)
        report["verified_dart_extended"] = dart_confirmed_coverage(display_rows, source_rows, fields=DART_EXTENDED_FIELDS)
        by_key, by_period = _source_index(source_rows)
        primary_unverifiable = set()
        for row in display_rows:
            if row.get("field") in DART_EXTENDED_FIELDS and row.get("value") is not None:
                status, _source, _via = match_cell(row, _candidates_for(row, by_key, by_period), share_history)
                if status == "unverifiable":
                    primary_unverifiable.add((_identity(row), row["field"]))
        report = fold_dart_extended_coverage(report, report["verified_dart_extended"],
                                              primary_unverifiable=primary_unverifiable,
                                              primary_013={k for k in unv013_keys if k[1] in DART_EXTENDED_FIELDS})
        report["worst_15"] = worst_unresolved(period_rows, source_rows)
        Path(args.coverage_report).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        if args.classification_csv:
            cells = classify_all_diff_cells(display_rows, source_rows, exception_keys=exception_keys, share_history=share_history)
            with Path(args.classification_csv).open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=["stock_code", "year", "quarter", "field", "report_type", "pg_value", "fnguide_value", "classification"])
                writer.writeheader(); writer.writerows(cells)
        print(json.dumps({"run_id": args.run_id, "headline": report["overall"], "scope": report["scope"]}, ensure_ascii=False))
        return
    # 외부 값 수집: (code, y, q, fs) -> {field: (value, source, fetched)}
    ext = {}
    for p in (RAW.iterdir() if RAW.exists() else []):
        if not p.is_dir():
            continue
        res, day = parse_code(p.name)
        for (y, q, fs), v in res.items():
            if isinstance(q, str):
                continue
            # parse_code derives this key from the raw YYMM header.  Never
            # allow a partial collection day or an unrelated report code to
            # create a verification row for another fiscal period.
            if not (isinstance(y, int) and y >= 2000 and q in (0, 1, 2, 3, 4)
                    and fs in ("CFS", "OFS")):
                continue
            fetched = v.get("_source_day", day)
            ext[(p.name, y, q, fs)] = {f: (v[f], "fnguide_wcomp_raw", fetched) for f in FIELDS if f in v}
    # Older snapshot rows do not carry a trustworthy period-level provenance
    # marker.  Preserve the last raw verification as a guard so a later,
    # mis-keyed snapshot cannot make a confirmed cell regress silently.
    prior_raw = {}
    for r in conn.execute("""SELECT DISTINCT ON (stock_code, year, quarter, report_type, field)
                                      stock_code, year, quarter, report_type, field, fnguide_value
                               FROM financial_field_verification_history
                              WHERE fnguide_source='fnguide_wcomp_raw'
                                AND fnguide_value IS NOT NULL
                              ORDER BY stock_code, year, quarter, report_type, field,
                                       verified_at DESC, run_id DESC""").fetchall():
        prior_raw[(r[0], r[1], r[2], r[3], r[4])] = r[5]
    snap_cols = ["revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity",
                 "operating_cf", "investing_cf", "financing_cf"]
    for r in conn.execute(f"""SELECT DISTINCT ON (stock_code, year, report_type) stock_code, year, report_type, fetched_at, {','.join(snap_cols)}, raw_data_json
                              FROM financial_source_snapshot WHERE data_source='fnguide' AND is_annual=1 AND source_url LIKE 'https://wcomp.fnguide.com%'
                              ORDER BY stock_code, year, report_type, fetched_at DESC""").fetchall():
        r = tuple(r)
        k = (r[0], r[1], 0, r[2])
        if k in ext:
            continue  # 원문이 우선
        provenance = snapshot_provenance(r[-1])
        ext[k] = {}
        for f, v in zip(snap_cols, r[4:-1]):
            if v is None:
                continue
            if f in ("net_income", "total_equity") and not (
                    f == "net_income" and provenance.get("net_income_basis") == "parent_preferred"):
                continue
            if snapshot_conflicts_with_raw(v, prior_raw.get((r[0], r[1], 0, r[2], f))):
                continue
            ext[k][f] = (v, "fnguide_wcomp_snapshot", str(r[3]))
    # 2026-10-21: 분기 FnGuide 검증 누락 수정.
    # 분기 수집기는 financial_source_snapshot에 wcomp 원문 후보를 저장했지만, 이 빌더가
    # 연간(is_annual=1)만 읽어 2024Q2~2026Q2의 분기 검증 건수가 거의 0으로 남았다.
    # 로컬 wcomp 원문(RAW)이 있으면 위와 같은 우선순위를 유지하고, 없을 때만 최신 분기
    # 스냅샷을 사용한다. 분기 스냅샷은 fetch_fnguide_all의 동일한 wcomp 파서 결과이며,
    # 원문 URL·수집 시각을 함께 보존하므로 TTM 검증 근거로 사용할 수 있다.
    for r in conn.execute(f"""SELECT DISTINCT ON (stock_code, year, quarter, report_type)
                                      stock_code, year, quarter, report_type, fetched_at, {','.join(snap_cols)}, raw_data_json
                              FROM financial_source_snapshot
                              WHERE data_source='fnguide' AND is_annual=0
                                AND quarter IN (1,2,3)
                                AND source_url LIKE 'https://wcomp.fnguide.com%'
                              ORDER BY stock_code, year, quarter, report_type, fetched_at DESC""").fetchall():
        r = tuple(r)
        # FnGuide snapshots were collected with calendar quarter labels, while
        # the ledger/KPI key is fiscal.  Convert before joining so a June/8/2
        # month issuer's calendar Q1 value cannot be compared to fiscal Q1.
        fiscal_key = snapshot_fiscal_key(r[0], r[1], r[2])
        if fiscal_key is None:
            continue
        k = (r[0], fiscal_key[0], fiscal_key[1], r[3])
        if k in ext:
            continue  # 로컬 wcomp 원문이 우선
        provenance = snapshot_provenance(r[-1])
        ext[k] = {}
        for f, v in zip(snap_cols, r[5:-1]):
            if v is None:
                continue
            if f in ("net_income", "total_equity") and not (
                    f == "net_income" and provenance.get("net_income_basis") == "parent_preferred"):
                continue
            if snapshot_conflicts_with_raw(v, prior_raw.get((r[0], r[1], r[2], r[3], f))):
                continue
            ext[k][f] = (v, "fnguide_wcomp_snapshot", str(r[4]))
    # 네이버(2026-10-10): 모바일 API 재수집(naver_finance_api, 실적만·회계 키) 우선. 옛 naver_financial(05-27 단일 수집, 달력 분기 키·추정치 미판별)은
    # 새 표에 그 종목이 없을 때만. 원칙(사용자 10-10): 네이버는 FnGuide 값을 쓰므로 둘은 100% 일치해야 하고, 다르면 우리 파싱 오류로 가정(목록 기록).
    nv = {(r[0], r[1], 0 if r[3] else r[2]): (r[4], r[5]) for r in map(tuple, conn.execute(
        "SELECT stock_code, year, quarter, is_annual, revenue, operating_profit FROM naver_financial").fetchall())}
    try:
        new_nv = {(r[0], r[1], r[2]): (r[3], r[4]) for r in map(tuple, conn.execute(
            "SELECT stock_code, fiscal_year, quarter, revenue, operating_profit FROM naver_finance_api WHERE NOT is_estimate").fetchall())}
    except Exception:
        conn.rollback(); new_nv = {}
    new_codes = {k[0] for k in new_nv}
    nv = {k: v for k, v in nv.items() if k[0] not in new_codes}
    nv.update(new_nv)
    naver_mismatch = []
    fx_codes = {r[0] for r in conn.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
    # Canonical is frozen by policy; KPI inputs come from the shared ledger reader.
    db = ledger_db_values(conn)
    # Selection is deliberately delegated to ledger_reader.  The canonical
    # tables are frozen and must not participate in KPI input selection.
    for r in read_financial_rows(conn):
        if r[2] < 2022:
            continue
        code, y, q, ann, fs = r[1], r[2], r[3], r[4], r[5]
        k = (code, y, 0 if ann else q, fs)
        base = dict(zip(FIELDS[:6] + ["depreciation_amortization"], r[6:13]))
        # Base cash-flow columns are cumulative for Q1-Q3; *_q are standalone.
        # Verification of base fields must not silently substitute *_q.
        if not ann:
            base.pop("depreciation_amortization")
        db.setdefault(k, base)
    # 2026-10-11: 현금흐름은 재무 행에 묶어 읽으면 ① 재무 행이 없을 때 ② 연간 두 벌(quarter 0·4)의 표기가 재무·현금흐름에서 다를 때
    # 원장 값이 있어도 'DB 없음'으로 나왔다 → 현금흐름 원장에서 직접 대표 행(정본이 고른 행 → quarter 0 → id)을 골라 덮어쓴다.
    cfdb = {}
    for r in read_cashflow_rows(conn):
        if r[2] < 2022 or r[3] is None:
            continue
        code, y, q, ann, fs = r[1], r[2], r[3], r[4], r[5]
        k = (code, y, 0 if ann else q, fs)
        if k in cfdb:
            continue
        cfdb[k] = dict(zip(["operating_cf", "investing_cf", "financing_cf", "capex", "depreciation"], r[6:11]))
        cfdb[k].update(dict(zip(["operating_cf_q", "investing_cf_q", "financing_cf_q", "capex_q", "depreciation_q"], r[11:16])))
    for k, v in cfdb.items():
        db.setdefault(k, {}).update(v)
    for k, v in quarterly_da_values(conn).items():
        if k in db and v is not None:
            db[k]["depreciation_amortization"] = v
    run_id = args.run_id or f"field_verif_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    now = datetime.now().isoformat(timespec="seconds")
    rows, st = [], collections.Counter()
    na_without_guard = 0
    na_with_guard = 0
    for (code, y, q, fs), fv in ext.items():
        d = db.get((code, y, q, fs)) or {}
        n = nv.get((code, y, q)) if fs == "CFS" else None
        for f, (sv, src, fetched) in fv.items():
            if f in ABS:
                sv = abs(sv)
            compared_column = f
            if f in ("operating_cf", "investing_cf", "financing_cf", "capex", "depreciation") and q not in (0,):
                compared_column = f + "_q"
            dv = d.get(compared_column)
            if dv is not None and f in ABS:
                dv = abs(dv)
            nval = (n[0] if f == "revenue" else n[1] if f == "operating_profit" else None) if n else None
            if nval is not None and abs(nval - sv) > 5.1e7:  # 네이버 억원 표시 반올림(±0.5억) 밖 = 파싱 의심
                naver_mismatch.append((code, y, q, fs, f, sv, nval, "naver_finance_api" if code in new_codes else "naver_financial(옛)"))
            if dv is None:
                if prelisting_or_delisted_na_without_price_guard(conn, code, y):
                    na_without_guard += 1
                na = prelisting_or_delisted_na(conn, code, y) if args.na_prelisting else None
                if na:
                    na_with_guard += 1
                status, cause = (("해당 없음", na) if na else ("미확인(DB 없음)", None))
            # DB–FnGuide uses the approved basis by reporting currency:
            # foreign issuers get the explicit 0.5% FX rule; KRW issuers
            # remain on the absolute 2,000,000 KRW gate.  `close()` is only
            # for the auxiliary Naver-vs-FnGuide comparison below.
            elif (close_fx_fnguide_05(dv, sv) if code in fx_codes else close_fg(dv, sv)):
                status = "확정(3소스)" if nval is not None and close(nval, sv) else "확정(2소스)"
                cause = "FX_0.5%" if code in fx_codes else "KRW_2M"
            else:
                status = "원인 조사"
                if nval is not None and close(nval, sv):
                    cause = "외부 2곳 일치·DB 다름(재작성 미반영 또는 DB 오류)"
                elif nval is not None and close(nval, dv):
                    cause = "네이버=DB, FnGuide 단독 차이"
                elif f in ("depreciation", "depreciation_amortization"):
                    cause = "감가상각: 현금흐름표 조정값 미수집(유형자산 값으로 채워진 행) — XBRL 재수집 대기"
                else:
                    cause = "미분류"
            st[status] += 1
            rows.append((code, y, q, fs, f, dv, sv, nval, status, cause, src, fetched, BASIS, now, run_id, compared_column))
    if args.dry_run:
        areas = kpi_metric_areas()
        reit, nondec, unknown_month = fiscal_scope_sets(conn)
        excluded_codes = reit | nondec
        keys = [tuple(r[:5]) for r in rows if r[0] not in excluded_codes and r[8] != "해당 없음"]
        baseline_candidates = {tuple(r) for r in conn.execute("SELECT stock_code, year, quarter, report_type, field FROM financial_field_baseline WHERE baseline_id='B20261009' AND field IN ('revenue','operating_profit','net_income','total_assets','total_liabilities','total_equity')").fetchall() if r[0] not in excluded_codes}
        baseline_created = False
        if (not BASELINE_KEYS.exists()) or len(BASELINE_KEYS.read_text(encoding="utf-8").splitlines()) - 1 != len(baseline_candidates):
            BASELINE_KEYS.parent.mkdir(parents=True, exist_ok=True)
            with BASELINE_KEYS.open("w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh); w.writerow(["stock_code", "year", "quarter", "report_type", "field"]); w.writerows(sorted(baseline_candidates))
            baseline_created = True
        with BASELINE_KEYS.open(newline="", encoding="utf-8") as fh:
            baseline = {(x["stock_code"], int(x["year"]), int(x["quarter"]), x["report_type"], x["field"]) for x in csv.DictReader(fh)}
        # The KPI denominator is the DB's latest full baseline, not the legacy
        # CSV (which predates CF/CapEx/depreciation keys and caused session drift).
        try:
            bl = conn.execute("SELECT baseline_id FROM financial_field_baseline ORDER BY created_at DESC LIMIT 1").fetchone()
            kpi_baseline = {tuple(r) for r in conn.execute(
                "SELECT stock_code, year, quarter, report_type, field FROM financial_field_baseline WHERE baseline_id=?",
                (bl[0],)).fetchall()} if bl else baseline
        except Exception:
            conn.rollback(); kpi_baseline = baseline
        exc = {tuple(r[:5]): r[5] for r in conn.execute("SELECT stock_code, year, quarter, report_type, field, reason_code FROM financial_field_exception").fetchall()}
        unverifiable = load_unverifiable_cells(conn)
        scope_rows = [r for r in rows if r[0] not in excluded_codes]
        scope_rows = [r for r in scope_rows if args.kpi_scope != "일반·고정분모" or tuple(r[:5]) in kpi_baseline]
        summary = summarize_kpi_scope(scope_rows, areas, exc, unverifiable, unknown_month)
        scope_summaries = {
            "일반·전체": summarize_kpi_scope([r for r in rows if r[0] not in excluded_codes], areas, exc, unverifiable, unknown_month),
            "일반·고정분모": summarize_kpi_scope(
                [r for r in rows if r[0] not in excluded_codes and tuple(r[:5]) in kpi_baseline], areas, exc, unverifiable, unknown_month
            ),
            "범위 제외·비12월": summarize_kpi_scope([r for r in rows if r[0] in nondec], areas, exc, unverifiable, unknown_month),
            "UNKNOWN 결산월": summarize_kpi_scope([r for r in rows if r[0] in unknown_month], areas, exc, unverifiable, unknown_month),
        }
        SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
        with gzip.open(SNAPSHOT_DIR / f"{run_id}.csv.gz", "wt", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh); w.writerow(["stock_code", "year", "quarter", "report_type", "field", "status", "cause", "exception"])
            for r in rows: w.writerow(list(r[:5]) + [r[8], r[9], exc.get(tuple(r[:5]), "")])
        write_unresolved_keys(run_id, scope_rows, set(), kpi_baseline, scope=args.kpi_scope,
                              unverifiable=unverifiable, metric_summary=exc,
                              expected={area: summary[area]["actual_remaining"] for area in KPI_AREAS if area in summary})
        current_scope = {tuple(r[:5]) for r in rows if r[0] not in excluded_codes and r[4] in {"revenue", "operating_profit", "net_income", "total_assets", "total_liabilities", "total_equity"} and r[8] != "해당 없음"}
        fixed_rows = [r for r in rows if tuple(r[:5]) in baseline]
        fixed_confirmed = sum(r[8].startswith("확정") for r in fixed_rows)
        fixed_unresolved = [r for r in fixed_rows if not r[8].startswith("확정")]
        fixed_explained = sum(exc.get(tuple(r[:5])) not in (None, "NOT_APPLICABLE") for r in fixed_unresolved)
        fixed_summary = {"baseline_file": str(BASELINE_KEYS), "baseline_created": baseline_created,
                         "baseline_keys": len(baseline), "current_keys": len(current_scope),
                         "added_keys": len(current_scope - baseline), "removed_keys": len(baseline - current_scope),
                         "confirmed": fixed_confirmed, "unresolved": len(baseline) - fixed_confirmed,
                         "explained_exception": fixed_explained,
                         "confirm_rate": round(100 * fixed_confirmed / len(baseline), 6) if baseline else None,
                         "resolution_rate": round(100 * (fixed_confirmed + fixed_explained) / len(baseline), 6) if baseline else None}
        out = ROOT / "research_outputs" / f"{run_id}_{'fxmatch' if args.fx_fnguide_match else 'baseline'}_dryrun.json"
        out.write_text(json.dumps({"run_id": run_id, "dry_run": True,
                                   "kpi_scope": args.kpi_scope,
                                   "fx_fnguide_match": args.fx_fnguide_match,
                                   "na_counts": {"without_price_guard": na_without_guard,
                                                 "with_close_positive_price_guard": na_with_guard},
                                   "rows": rows, "summary": summary, "scope_summaries": scope_summaries,
                                   "fixed_baseline": fixed_summary}, ensure_ascii=False, indent=1, default=str))
        print(run_id, len(rows), "필드", dict(st), "NA", {"without_price_guard": na_without_guard,
              "with_close_positive_price_guard": na_with_guard}, "dry-run", out)
        return
    measurement_execute(conn, DDL)
    measurement_execute(conn, HISTORY_DDL)
    measurement_execute(conn, f"CREATE INDEX IF NOT EXISTS {HISTORY_KEY_INDEX} ON financial_field_verification_history (stock_code,year,quarter,report_type,field,verified_at DESC)")
    # The history-delta INSERT needs the immediately preceding run once, then
    # probes that run by its primary key.  Without this covering index the
    # planner repeatedly scans/sorts the 3M+ row history while evaluating the
    # correlated latest-run subquery.
    measurement_execute(conn, f"CREATE INDEX IF NOT EXISTS {HISTORY_LATEST_INDEX} ON financial_field_verification_history (verified_at DESC, run_id)")
    measurement_execute(conn, "ALTER TABLE financial_field_verification ADD COLUMN IF NOT EXISTS compared_column TEXT")
    measurement_execute(conn, "ALTER TABLE financial_field_verification_history ADD COLUMN IF NOT EXISTS compared_column TEXT")
    # Append-only snapshot must precede the destructive rebuild.  Compare with
    # the immediately preceding history run, not with any historical row: an
    # old identical value must not suppress an intervening change.
    measurement_execute(conn, """WITH latest AS (
            SELECT run_id
            FROM financial_field_verification_history
            WHERE run_id <> (SELECT run_id FROM financial_field_verification LIMIT 1)
            ORDER BY verified_at DESC LIMIT 1
        )
        INSERT INTO financial_field_verification_history
        (stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value,status,cause,
         fnguide_source,fnguide_fetched,basis_version,verified_at,run_id,compared_column)
        SELECT v.stock_code,v.year,v.quarter,v.report_type,v.field,v.db_value,v.fnguide_value,v.naver_value,v.status,v.cause,
               v.fnguide_source,v.fnguide_fetched,v.basis_version,v.verified_at,v.run_id,v.compared_column
        FROM financial_field_verification v
        LEFT JOIN latest ON TRUE
        LEFT JOIN financial_field_verification_history h
          ON h.run_id = latest.run_id
         AND h.stock_code=v.stock_code AND h.year=v.year AND h.quarter=v.quarter
         AND h.report_type=v.report_type AND h.field=v.field
        WHERE latest.run_id IS NULL
           OR h.stock_code IS NULL
           OR h.status IS DISTINCT FROM v.status
           OR h.db_value IS DISTINCT FROM v.db_value
           OR h.fnguide_value IS DISTINCT FROM v.fnguide_value
           OR h.naver_value IS DISTINCT FROM v.naver_value""")
    measurement_execute(conn, "DELETE FROM financial_field_verification")
    for i in range(0, len(rows), 5000):
        measurement_executemany(conn, """INSERT INTO financial_field_verification(stock_code,year,quarter,report_type,field,db_value,fnguide_value,naver_value,
                            status,cause,fnguide_source,fnguide_fetched,basis_version,verified_at,run_id,compared_column) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                         rows[i:i + 5000])
    # 2026-10-09 PLAN P8: 세 지표(대조분 일치율·전체 확정률·원 단위 정밀도)를 영역별로 매일 기록 — 진척 추적(FINANCIAL §7 '지표 이름 고정')
    areas = kpi_metric_areas()
    measurement_execute(conn, """CREATE TABLE IF NOT EXISTS data_quality_metrics_daily (run_id TEXT, measured_at TEXT, area TEXT, total_cells INT,
                    confirmed INT, investigating INT, db_missing INT, actual_remaining INT, confirmed_eok_rounded INT, match_rate_compared DOUBLE PRECISION,
                    confirm_rate_all DOUBLE PRECISION, precision_rate DOUBLE PRECISION, fx_1pct_cells INT DEFAULT 0)""")
    try:
        measurement_execute(conn, "ALTER TABLE data_quality_metrics_daily ADD COLUMN IF NOT EXISTS fx_1pct_cells INT DEFAULT 0")
    except Exception:
        conn.rollback()
    # 2026-10-09 D-1(조건부 승인): '설명된 예외'는 분모에서 빼지 않는다 — 외부 확정률(confirm_rate_all)과 별도로 해결률을 기록.
    # 해결 = 확정 + 원문 근거가 붙은 설명된 예외(financial_field_exception, 미확정 칸만) + 대상 아님(같은 표 reason_code='NOT_APPLICABLE')
    measurement_execute(conn, """CREATE TABLE IF NOT EXISTS financial_field_exception (stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
                    reason_code TEXT, dart_evidence TEXT, db_value DOUBLE PRECISION, fnguide_value DOUBLE PRECISION, naver_value DOUBLE PRECISION,
                    exclusion_reason TEXT, approved_basis TEXT, run_id TEXT, created_at TEXT,
                    PRIMARY KEY (stock_code, year, quarter, report_type, field))""")
    for col in ("actual_remaining INT", "explained_exception INT", "not_applicable INT", "resolution_rate DOUBLE PRECISION", "exception_share DOUBLE PRECISION"):
        try:
            measurement_execute(conn, f"ALTER TABLE data_quality_metrics_daily ADD COLUMN IF NOT EXISTS {col}")
        except Exception:
            conn.rollback()
    try:
        measurement_execute(conn, "ALTER TABLE data_quality_metrics_daily ADD COLUMN IF NOT EXISTS kpi_note TEXT")
    except Exception:
        conn.rollback()
    exc = {tuple(r[:5]): r[5] for r in conn.execute(
        "SELECT stock_code, year, quarter, report_type, field, reason_code FROM financial_field_exception").fetchall()}
    unverifiable = load_unverifiable_cells(conn)
    # 2026-10-10(사용자·외부 검토): 확정률을 하나로 말하지 않는다. kpi_scope로 분리 기록 —
    #   '전체(리츠 포함)'(이전과 같은 정의) · '일반·전체'(리츠 분리) · '일반·고정분모'(기준선 칸만 = 같은 칸끼리 개선률) ·
    #   '일반·신규 대조'(기준선 뒤 새로 들어온 칸 — 기존 품질 악화로 읽지 말 것) · '리츠(6개월 결산)'(D-8: 일반 KPI에서 분리, 별도 추적)
    for col in ("kpi_scope TEXT", "baseline_id TEXT"):
        try:
            measurement_execute(conn, f"ALTER TABLE data_quality_metrics_daily ADD COLUMN IF NOT EXISTS {col}")
        except Exception:
            conn.rollback()
    reit, nondec, unknown_month = fiscal_scope_sets(conn)
    excluded_codes = reit | nondec
    try:
        bl = conn.execute("SELECT baseline_id FROM financial_field_baseline ORDER BY created_at DESC LIMIT 1").fetchone()
        baseline_id = bl[0] if bl else None
        base = {tuple(r) for r in conn.execute("SELECT stock_code, year, quarter, report_type, field FROM financial_field_baseline WHERE baseline_id=?",
                                               (baseline_id,)).fetchall()} if baseline_id else set()
    except Exception:
        conn.rollback(); baseline_id, base = None, set()
    scopes = [("전체(리츠 포함)", rows), ("일반·전체", [r for r in rows if r[0] not in excluded_codes]), ("리츠(6개월 결산)", [r for r in rows if r[0] in reit]), ("비12월 결산(제외)", [r for r in rows if r[0] in nondec]), ("UNKNOWN 결산월", [r for r in rows if r[0] in unknown_month])]
    if base:
        scopes += [("일반·고정분모", [r for r in rows if r[0] not in excluded_codes and tuple(r[:5]) in base]),
                   ("일반·신규 대조", [r for r in rows if r[0] not in excluded_codes and tuple(r[:5]) not in base])]
    try:
        has_unverifiable_metric = bool(conn.execute("""SELECT EXISTS (
            SELECT 1 FROM information_schema.columns
            WHERE table_name='data_quality_metrics_daily' AND column_name='unverifiable_cells')""").fetchone()[0])
    except Exception:
        conn.rollback(); has_unverifiable_metric = False
    metric_columns = "run_id, measured_at, area, total_cells, confirmed, investigating, db_missing, actual_remaining, confirmed_eok_rounded, match_rate_compared, confirm_rate_all, precision_rate, explained_exception, not_applicable, resolution_rate, exception_share, kpi_scope, baseline_id, fx_1pct_cells, kpi_note"
    if has_unverifiable_metric:
        metric_columns += ", unverifiable_cells"
    placeholders = ",".join("?" for _ in metric_columns.split(","))
    for scope, srows in scopes:
      for area, fs_ in areas.items():
        all_sub = [r for r in srows if r[4] in fs_ and r[8] != "해당 없음"]
        all_sub, out_of_scope_n = _metric_scope_rows(all_sub)
        unverifiable_n = sum(1 for r in all_sub if tuple(r[:5]) in unverifiable)
        sub = [r for r in all_sub if tuple(r[:5]) not in unverifiable]
        cf = [r for r in sub if r[8].startswith("확정")]
        inv = sum(1 for r in sub if r[8].startswith("원인"))
        miss = sum(1 for r in sub if r[8].startswith("미확인"))
        eok = sum(1 for r in cf if r[5] not in (None, 0) and abs(r[5]) % 1e8 < 0.5 and r[6] is not None and abs(r[6]) % 1e8 >= 0.5)
        un = [r for r in sub if not r[8].startswith("확정")]
        ex_n = sum(1 for r in un if exc.get(tuple(r[:5])) not in (None, "NOT_APPLICABLE"))
        na_n = sum(1 for r in un if exc.get(tuple(r[:5])) == "NOT_APPLICABLE")
        fx_n = sum(1 for r in sub if r[0] in fx_codes)
        explained = ex_n
        actual_remaining = len(sub) - len(cf) - explained
        metric_values = (run_id, now, area, len(sub), len(cf), inv, miss, actual_remaining, eok,
              round(100 * len(cf) / (len(cf) + inv), 4) if cf or inv else None,
              round(100 * len(cf) / len(sub), 4) if sub else None,
              round(100 * (len(cf) - eok) / len(cf), 4) if cf else None,
              ex_n, na_n,
              round(100 * (len(cf) + ex_n + na_n) / len(sub), 4) if sub else None,
              round(100 * ex_n / len(sub), 4) if sub else None, scope, baseline_id if "고정" in scope or "신규" in scope else None, fx_n,
              f"{KPI_DECISION_NOTE}; {OFS_CFS_OUT_OF_SCOPE_NOTE}; 검증 불가={unverifiable_n}칸(Open Item); out_of_scope={out_of_scope_n}")
        if has_unverifiable_metric:
            metric_values += (unverifiable_n,)
        measurement_execute(conn, f"INSERT INTO data_quality_metrics_daily ({metric_columns}) VALUES ({placeholders})", metric_values)
    fixed_rows = [r for r in rows if r[0] not in excluded_codes and tuple(r[:5]) in base and r[8] != "해당 없음"]
    expected_unresolved = fixed_expected_unresolved(
        fixed_rows, exc, unverifiable, unknown_month
    )
    write_unresolved_keys(run_id, rows, excluded_codes, base, scope="일반·고정분모",
                          unverifiable=unverifiable, metric_summary=exc,
                          expected=expected_unresolved)
    conn.commit()
    # 네이버 ≠ FnGuide 목록(파싱 의심, 2026-10-10 원칙) — 매 실행 덮어씀
    _mm = json.dumps({"run_id": run_id, "count": len(naver_mismatch), "by_source": dict(collections.Counter(x[7] for x in naver_mismatch)),
                      "rows": naver_mismatch}, ensure_ascii=False, indent=1, default=str)
    _od = ROOT / "research_outputs" / "financial_rereview_20261002"
    (_od / "naver_fnguide_mismatch_latest.json").write_text(_mm)
    (_od / "naver_fnguide_mismatch_history").mkdir(exist_ok=True)
    (_od / "naver_fnguide_mismatch_history" / f"{run_id}.json").write_text(_mm)  # 10-10: latest 덮어쓰기로 직전 목록이 사라지지 않게
    print(run_id, len(rows), "필드", dict(st), "네이버≠FnGuide", len(naver_mismatch))


if __name__ == "__main__":
    main()
