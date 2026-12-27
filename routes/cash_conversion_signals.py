"""API for cash-conversion quality signals."""

from __future__ import annotations

from db_compat import connect_primary_db
import sqlite3
import subprocess
import sys
import math
from pathlib import Path

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel, Field


router = APIRouter()
DB_PATH = "/Volumes/Realtek_NVME/stock_dashboard/runtime/stock.db"
ROOT = Path("/Volumes/Realtek_NVME/stock_dashboard/runtime")


class ScreenRule(BaseModel):
    field: str
    op: str = "gte"
    value: float | str | None = None


class ScreenRequest(BaseModel):
    rules: list[ScreenRule] = Field(default_factory=list, max_length=30)
    join: str = Field(default="AND", pattern="^(AND|OR)$")
    fs_div: str = Field(default="CFS", pattern="^(CFS|OFS|ALL)$")
    limit: int = Field(default=200, ge=1, le=500)
    offset: int = Field(default=0, ge=0, le=100000)


_SCREEN_FIELDS = {
    "rolling4_fcf_margin_pct", "rolling4_free_cf", "rolling4_operating_cf",
    "rolling4_revenue", "rolling4_ocf_positive_quarters", "fcf_yoy_pct",
    "ocf_margin_pct", "fcf_margin_pct", "free_cf", "operating_cf",
    "capex", "revenue", "operating_profit", "signal_score", "risk_score",
    "fiscal_year", "fiscal_quarter", "sector_large", "market", "quality_flag",
    "revenue_mismatch_suspect",
}
_SCREEN_OPS = {"gte", "gt", "lte", "lt", "eq", "neq", "contains", "is_not_null", "is_null"}
_SCREEN_NUMERIC_FIELDS = {
    "rolling4_fcf_margin_pct", "rolling4_free_cf", "rolling4_operating_cf",
    "rolling4_revenue", "rolling4_ocf_positive_quarters", "fcf_yoy_pct",
    "ocf_margin_pct", "fcf_margin_pct", "free_cf", "operating_cf", "capex",
    "revenue", "operating_profit", "signal_score", "risk_score",
    "fiscal_year", "fiscal_quarter", "revenue_mismatch_suspect",
}
_SCREEN_TEXT_FIELDS = {"sector_large", "market", "quality_flag"}


@router.post("/screen")
def screen_cash_conversion_signals(payload: ScreenRequest):
    """Latest-per-stock configurable AND/OR screener; read-only.

    This POST is intentionally a public read exception: the request carries
    screen criteria, but it never mutates the cash-conversion signal store.
    The exact path/method is allowlisted in ``security_gate.py``; other POSTs
    under this prefix remain owner-protected.
    """
    # This public read-via-POST path must be safe even when the signal table
    # has not been provisioned yet.  Use a database read-only session and do
    # not call _ensure_table: that helper performs CREATE/ALTER/COMMIT.
    conn = _db(readonly=True)
    try:
        for rule in payload.rules:
            if rule.field not in _SCREEN_FIELDS:
                raise HTTPException(status_code=400, detail=f"지원하지 않는 지표: {rule.field}")
            if rule.op not in _SCREEN_OPS:
                raise HTTPException(status_code=400, detail=f"지원하지 않는 연산자: {rule.op}")
            if rule.op not in {"is_null", "is_not_null"}:
                if rule.value is None or (isinstance(rule.value, str) and not rule.value.strip()):
                    raise HTTPException(status_code=400, detail=f"조건 {rule.field}: 비교값이 필요합니다")
                if rule.field in _SCREEN_NUMERIC_FIELDS:
                    if rule.op == "contains":
                        raise HTTPException(status_code=400, detail=f"숫자 지표에는 '포함'을 사용할 수 없습니다: {rule.field}")
                    try:
                        value = float(rule.value)
                    except (TypeError, ValueError):
                        raise HTTPException(status_code=400, detail=f"숫자값이 아닙니다: {rule.field}")
                    if not math.isfinite(value):
                        raise HTTPException(status_code=400, detail=f"유효하지 않은 숫자값입니다: {rule.field}")
                    rule.value = value
                elif rule.field in _SCREEN_TEXT_FIELDS and rule.op not in {"eq", "neq", "contains"}:
                    raise HTTPException(status_code=400, detail=f"텍스트 지표에는 숫자 비교를 사용할 수 없습니다: {rule.field}")
        if not _table_available(conn):
            return {
                "available": False, "returned": 0, "limit": payload.limit,
                "offset": payload.offset, "truncated": False, "has_more": False,
                "join": payload.join, "fs_div": payload.fs_div,
                "rules": [r.model_dump() for r in payload.rules], "signals": [],
            }
        fs_clause = "" if payload.fs_div == "ALL" else "AND fs_div=?"
        params: list = [payload.fs_div] if payload.fs_div != "ALL" else []
        conditions: list[str] = []
        for rule in payload.rules:
            col = rule.field
            if rule.op == "is_not_null": conditions.append(f"{col} IS NOT NULL"); continue
            if rule.op == "is_null": conditions.append(f"{col} IS NULL"); continue
            if rule.op == "contains": conditions.append(f"COALESCE(CAST({col} AS TEXT),'') ILIKE ?"); params.append(f"%{rule.value}%"); continue
            if rule.op == "eq": sqlop = "="
            elif rule.op == "neq": sqlop = "<>"
            elif rule.op == "gte": sqlop = ">="
            elif rule.op == "gt": sqlop = ">"
            elif rule.op == "lte": sqlop = "<="
            else: sqlop = "<"
            conditions.append(f"{col} {sqlop} ?")
            params.append(rule.value)
        condition_sql = f" {payload.join} ".join(conditions)
        params.extend([payload.limit + 1, payload.offset])
        rows = conn.execute(f"""
            WITH latest AS (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY stock_code, fs_div ORDER BY fiscal_year DESC, fiscal_quarter DESC, updated_at DESC
                ) AS rn
                FROM cash_conversion_signals
                WHERE 1=1 {fs_clause}
            )
            SELECT * FROM latest
            WHERE rn=1 {('AND (' + condition_sql + ')') if conditions else ''}
            ORDER BY COALESCE(rolling4_fcf_margin_pct, fcf_margin_pct, 0) DESC, stock_code
            LIMIT ? OFFSET ?
        """, params).fetchall()
        truncated = len(rows) > payload.limit
        rows = [{k: v for k, v in dict(r).items() if k != "rn"} for r in rows[:payload.limit]]
        return {"returned": len(rows), "limit": payload.limit, "offset": payload.offset,
                "truncated": truncated, "has_more": truncated,
                "join": payload.join, "fs_div": payload.fs_div,
                "rules": [r.model_dump() for r in payload.rules], "signals": rows}
    finally:
        conn.close()


def _db(*, readonly: bool = False) -> sqlite3.Connection:
    conn = connect_primary_db(timeout=30, readonly=readonly)
    conn.row_factory = sqlite3.Row
    return conn


def _table_available(conn: sqlite3.Connection) -> bool:
    """Return table presence without DDL or writes (including on PostgreSQL)."""
    try:
        conn.execute("SELECT 1 FROM cash_conversion_signals LIMIT 0")
    except Exception:
        return False
    return True


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS cash_conversion_signals (
            stock_code TEXT NOT NULL,
            stock_name TEXT,
            market TEXT,
            sector_large TEXT,
            fiscal_year INTEGER NOT NULL,
            fiscal_quarter INTEGER NOT NULL,
            fs_div TEXT NOT NULL,
            revenue REAL,
            operating_profit REAL,
            net_income REAL,
            operating_cf REAL,
            capex REAL,
            free_cf REAL,
            trade_receivable REAL,
            ocf_margin_pct REAL,
            fcf_margin_pct REAL,
            ocf_to_net_income_pct REAL,
            receivable_to_revenue_pct REAL,
            rolling4_revenue REAL,
            rolling4_operating_cf REAL,
            rolling4_free_cf REAL,
            rolling4_ocf_margin_pct REAL,
            rolling4_fcf_margin_pct REAL,
            rolling4_ocf_positive_quarters INTEGER,
            revenue_qoq_pct REAL,
            operating_cf_qoq_pct REAL,
            receivable_qoq_pct REAL,
            signal_type TEXT,
            signal_score INTEGER DEFAULT 0,
            risk_score INTEGER DEFAULT 0,
            signal_label TEXT,
            quality_flag TEXT DEFAULT 'ok',
            source_json TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (stock_code, fiscal_year, fiscal_quarter, fs_div)
        )
    """)
    existing = {row[1] for row in conn.execute("PRAGMA table_info(cash_conversion_signals)").fetchall()}
    for col, typ in {
        "rolling4_revenue": "REAL",
        "rolling4_operating_cf": "REAL",
        "rolling4_free_cf": "REAL",
        "rolling4_ocf_margin_pct": "REAL",
        "rolling4_fcf_margin_pct": "REAL",
        "rolling4_ocf_positive_quarters": "INTEGER",
    }.items():
        if col not in existing:
            conn.execute(f"ALTER TABLE cash_conversion_signals ADD COLUMN {col} {typ}")
    conn.commit()


@router.get("/top")
def get_top_cash_conversion_signals(
    mode: str = Query(default="all", pattern="^(all|good|risk)$"),
    min_score: int = Query(default=4, ge=0, le=10),
    limit: int = Query(default=100, ge=5, le=300),
    fs_div: str = Query(default="CFS", pattern="^(CFS|OFS|ALL)$"),
):
    conn = _db()
    try:
        _ensure_table(conn)
        fs_clause = "" if fs_div == "ALL" else "AND fs_div=?"
        metric_clause = {
            "good": "AND signal_score >= ?",
            "risk": "AND risk_score >= ?",
            "all": "AND (signal_score >= ? OR risk_score >= ?)",
        }[mode]
        params: list = [min_score, min_score] if mode == "all" else [min_score]
        if fs_div != "ALL":
            params.append(fs_div)
        params.append(limit)
        rows = conn.execute(
            f"""
            SELECT *
            FROM cash_conversion_signals
            WHERE 1=1
              {metric_clause}
              {fs_clause}
            ORDER BY fiscal_year DESC, fiscal_quarter DESC,
                     CASE WHEN COALESCE(signal_score,0) >= COALESCE(risk_score,0)
                          THEN COALESCE(signal_score,0) ELSE COALESCE(risk_score,0) END DESC,
                     COALESCE(ocf_margin_pct,0) DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
        latest_params: list = []
        latest_fs_clause = ""
        if fs_div != "ALL":
            latest_fs_clause = "WHERE fs_div=?"
            latest_params.append(fs_div)
        latest = conn.execute(
            f"SELECT MAX(fiscal_year || 'Q' || fiscal_quarter) FROM cash_conversion_signals {latest_fs_clause}",
            latest_params,
        ).fetchone()[0]
        # 2026-09 신규: 배치가 실제로 마지막 실행된 시각(신선도) 노출 —
        # 이 파이프라인이 상류 잡 실패로 39일간 조용히 정체된 적이 있어
        # 프론트에서 오래된 데이터를 최신처럼 보여주는 걸 방지.
        rebuilt_at = conn.execute("SELECT MAX(updated_at) FROM cash_conversion_signals").fetchone()[0]
        return {"count": len(rows), "latest_period": latest, "last_rebuilt_at": rebuilt_at, "signals": [dict(r) for r in rows]}
    finally:
        conn.close()


@router.get("/stock/{stock_code}")
def get_stock_cash_conversion_signal(
    stock_code: str,
    fs_div: str = Query(default="CFS", pattern="^(CFS|OFS|ALL)$"),
):
    conn = _db()
    try:
        _ensure_table(conn)
        fs_clause = "" if fs_div == "ALL" else "AND fs_div=?"
        params: list = [stock_code]
        if fs_div != "ALL":
            params.append(fs_div)
        rows = conn.execute(
            f"""
            SELECT *
            FROM cash_conversion_signals
            WHERE stock_code=?
              {fs_clause}
            ORDER BY fiscal_year ASC, fiscal_quarter ASC, fs_div ASC
            """,
            params,
        ).fetchall()
        return {
            "stock_code": stock_code,
            "count": len(rows),
            "latest": dict(rows[-1]) if rows else None,
            "history": [dict(r) for r in rows],
        }
    finally:
        conn.close()


@router.post("/rebuild")
def rebuild_cash_conversion_signals(since_year: int = Query(default=2020, ge=2015, le=2030)):
    script = ROOT / "scripts" / "build_cash_conversion_signals.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--since-year", str(since_year)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=900,
    )
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout[-2000:],
        "stderr": proc.stderr[-2000:],
    }
