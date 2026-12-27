#!/usr/bin/env python3
"""Backfill one reported half-year period from OpenDART into PostgreSQL.

The DART all-accounts API exposes standalone Q2 income in ``thstrm_amount``
and half-year cumulative income in ``thstrm_add_amount``.  The canonical
``financial_data`` quarterly rows use the standalone value.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import sys
import time
import threading
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from collectors.dart_collector import _parse_cf_df, _parse_fin_df
from dart_key_manager import RotatingOpenDartReader, get_dart_api_keys
from database import engine
from write_protection import safe_collector_update
from scripts.review import da_evidence
# Compatibility name retained for the existing capex-path regression test;
# unlike the old import, this alias is collector-aware.
safe_update = safe_collector_update
from data_write_gate import gate_cashflow_row

LOG = logging.getLogger("dart_q2_backfill")
REPORT_CODE = "11012"

# A Q2 recollection is a fallback path.  It must never replace a value that
# was already repaired/approved by a more authoritative path.
PROTECTED_DATA_SOURCE_MARKERS = (
    "fnguide_direct",
    "r1_",
    "n1_",
    "fx_",
    "restated",
    "ofs_fill",
    "q2_fix84",
    "official_fill",
    "da_direct",
    "q2_fix",
    "repair_",
)


def protected_data_source_marker(data_source: str | None) -> str | None:
    """Return the repair marker that makes a row immutable to this fallback."""
    source = (data_source or "").lower()
    return next((marker for marker in PROTECTED_DATA_SOURCE_MARKERS if marker in source), None)


def _safe_q2_capex_update(conn, row_id: int, capex):
    """Route Q2 CapEx writes through the shared repair protection guard."""
    if capex is None:
        return {"updated": False, "reason": "null_input"}
    return safe_update(conn, "cash_flow_data", row_id, {"capex": capex})


def coalesce_existing(existing, incoming):
    """Keep an existing value when the newly parsed value is NULL."""
    return existing if incoming is None else incoming


def eligible_filed_codes(year: int) -> list[str]:
    period = f"%({year}.06)%"
    sql = text("""
        WITH latest_universe AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY stock_code ORDER BY base_date DESC NULLS LAST, id DESC
            ) rn
            FROM stock_universe
        ), eligible AS (
            SELECT stock_code
            FROM latest_universe u
            WHERE rn = 1
              AND COALESCE(stock_type, '보통주') = '보통주'
              AND market IN ('유가증권','코스피','코스닥','KOSPI','KOSDAQ')
              AND stock_code ~ '^[0-9]{6}$'
              AND COALESCE(stock_name, '') NOT LIKE '%ETF%'
              AND COALESCE(stock_name, '') NOT LIKE '%ETN%'
              AND EXISTS (
                  SELECT 1 FROM price_history p
                  WHERE p.stock_code=u.stock_code
                    AND p.date::date >= (
                        SELECT MAX(date::date)-INTERVAL '30 days' FROM price_history
                    )
              )
        )
        SELECT DISTINCT d.stock_code
        FROM dart_disclosures d JOIN eligible e USING (stock_code)
        WHERE d.report_nm LIKE '%반기보고서%'
          AND d.report_nm LIKE :period
        ORDER BY d.stock_code
    """)
    with engine.connect() as conn:
        return [str(row[0]).zfill(6) for row in conn.execute(sql, {"period": period})]


def verified_codes(year: int) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT DISTINCT stock_code FROM financial_data
            WHERE year=:year AND quarter=2 AND is_annual=FALSE
              AND data_source='dart_q2_verified'
        """), {"year": year})
        return {str(row[0]).zfill(6) for row in rows}


def balance_identity_failure_codes(year: int) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT DISTINCT stock_code FROM financial_data
            WHERE year=:year AND quarter=2 AND is_annual=FALSE
              AND data_source='dart_q2_verified'
              AND total_assets IS NOT NULL
              AND total_liabilities IS NOT NULL
              AND total_equity IS NOT NULL
              AND ABS(total_assets-total_liabilities-total_equity)
                  > GREATEST(ABS(total_assets)*0.02, 1000000)
        """), {"year": year})
        return {str(row[0]).zfill(6) for row in rows}


def core_null_codes(year: int) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(text("""
            SELECT DISTINCT stock_code FROM financial_data
            WHERE year=:year AND quarter=2 AND is_annual=FALSE
              AND data_source='dart_q2_verified'
              AND (revenue IS NULL OR net_income IS NULL
                   OR total_assets IS NULL OR total_equity IS NULL)
        """), {"year": year})
        return {str(row[0]).zfill(6) for row in rows}


def _upsert_financial(conn, code: str, year: int, report_type: str, values: dict) -> dict:
    params = {
        "code": code, "year": year, "report_type": report_type,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        **{k: values.get(k) for k in (
            "revenue", "operating_profit", "net_income", "total_assets",
            "total_liabilities", "total_equity", "capital_stock", "eps",
            "bps", "dps", "cash", "total_shares", "depreciation_amortization",
        )},
    }
    row = conn.execute(text("""
        SELECT id, data_source, depreciation_amortization FROM financial_data
        WHERE stock_code=:code AND year=:year AND quarter=2
          AND is_annual=FALSE AND report_type=:report_type
        ORDER BY CASE
          WHEN data_source='dart_q2_verified' THEN 0
          WHEN data_source IS NULL THEN 1
          WHEN data_source='dart' THEN 2 ELSE 3 END, id DESC
        LIMIT 1
    """), params).first()
    if row is not None:
        # Check the legacy source marker before the write-gate's auxiliary
        # lookups.  Besides avoiding needless work, this preserves the
        # fail-closed early return for narrow read-only row adapters.
        marker = protected_data_source_marker(row[1])
        if marker is not None:
            return {"action": "skipped_protected", "row_id": row[0],
                    "marker": marker, "protected_fields": ["*"]}
    ok, fixed, reason = gate_cashflow_row(conn, {
        "stock_code": code, "year": year, "quarter": 2,
        "is_annual": False, "report_type": report_type,
        "data_source": "dart_q2_verified",
        "existing_data_source": row[1] if row is not None else None,
        **params,
    })
    if not ok:
        return {"action": "skipped_gate", "reason": reason}
    params.update({k: fixed.get(k) for k in ("operating_cf", "investing_cf", "financing_cf", "capex", "cash_end", "depreciation")})
    if row is None:
        da_candidate = params.get("depreciation_amortization")
        da_components = values.get("_da_components")
        # The INSERT creates the row only.  D&A is applied below through the
        # evidence boundary so a fresh row cannot bypass safe_update.
        params["depreciation_amortization"] = None
        conn.execute(text("""
            INSERT INTO financial_data
              (stock_code,year,quarter,is_annual,report_type,data_source,created_at,
               revenue,operating_profit,net_income,total_assets,total_liabilities,
               total_equity,capital_stock,eps,bps,dps,cash,total_shares,
               depreciation_amortization)
            VALUES
              (:code,:year,2,FALSE,:report_type,'dart_q2_verified',:created_at,
               :revenue,:operating_profit,:net_income,:total_assets,:total_liabilities,
               :total_equity,:capital_stock,:eps,:bps,:dps,:cash,:total_shares,
               :depreciation_amortization)
            RETURNING id
        """), params)
        inserted = conn.execute(text("""
            SELECT id FROM financial_data
            WHERE stock_code=:code AND year=:year AND quarter=2
              AND is_annual=FALSE AND report_type=:report_type
            ORDER BY id DESC LIMIT 1
        """), params).first()
        if da_candidate is not None and da_components and inserted is not None:
            da_result = da_evidence.guarded_update(
                conn, "financial_data", inserted[0],
                field="depreciation_amortization", components=da_components,
                current_value=None, candidate_value=da_candidate,
                apply=True, writer=__name__,
            ).get("write", {})
            return {
                "action": "inserted" if da_result.get("updated") else "inserted_da_held",
                "row_id": inserted[0],
                "protected_fields": da_result.get("protected_fields", []),
            }
        return {"action": "inserted", "row_id": inserted[0] if inserted else None,
                "protected_fields": ["depreciation_amortization"] if da_candidate is not None else []}
    else:
        # Keep compatibility with the narrow two-column row doubles used by
        # existing protection tests and older adapters.  PostgreSQL returns
        # the new D&A column; a legacy-shaped row simply has no current D&A
        # value, which is safe because the evidence gate still requires
        # explicit components before any D&A write.
        row_id, data_source = row[0], row[1]
        current_da = row[2] if len(row) > 2 else None
        params["row_id"] = row_id
        updates = {k: params.get(k) for k in (
            "revenue", "operating_profit", "net_income", "total_assets",
            "total_liabilities", "total_equity", "capital_stock", "eps",
            "bps", "dps", "cash", "total_shares", "depreciation_amortization",
        )}
        updates = {k: v for k, v in updates.items() if v is not None}
        if not updates:
            return {"action": "updated", "row_id": row_id, "protected_fields": []}
        if "depreciation_amortization" in updates:
            components = values.get("_da_components")
            if not components:
                updates.pop("depreciation_amortization")
                da_result = {"updated": False, "protected_fields": ["depreciation_amortization"],
                             "reason": "da_evidence_required"}
            else:
                da_result = da_evidence.guarded_update(
                    conn, "financial_data", row_id,
                    field="depreciation_amortization", components=components,
                    current_value=current_da,
                    candidate_value=updates.pop("depreciation_amortization"),
                    apply=True, writer=__name__)
                da_result = da_result.get("write", {})
        else:
            da_result = {"updated": False, "protected_fields": []}
        # Do not change data_source on a row containing an approved cell: doing
        # so would erase the marker that explains why that cell is protected.
        result = safe_collector_update(conn, "financial_data", row_id, updates)
        result["protected_fields"] = result.get("protected_fields", []) + da_result.get("protected_fields", [])
        result["updated"] = result.get("updated") or da_result.get("updated", False)
        if not result.get("protected_fields"):
            result = safe_collector_update(conn, "financial_data", row_id, {
                "data_source": "dart_q2_verified", "created_at": params["created_at"]
            })
        return {"action": "updated" if result.get("updated") else "skipped_protected",
                "row_id": row_id, "protected_fields": result.get("protected_fields", [])}


def _upsert_cashflow(conn, code: str, year: int, report_type: str, values: dict) -> dict:
    params = {
        "code": code, "year": year, "report_type": report_type,
        **{k: values.get(k) for k in (
            "operating_cf", "investing_cf", "financing_cf", "capex",
            "cash_end", "depreciation",
        )},
    }
    row = conn.execute(text("""
        SELECT id, data_source FROM cash_flow_data
        WHERE stock_code=:code AND year=:year AND quarter=2 AND is_annual=FALSE
        ORDER BY CASE WHEN report_type='CFS' THEN 0 ELSE 1 END, id DESC
        LIMIT 1
    """), params).first()
    if row is None:
        conn.execute(text("""
            INSERT INTO cash_flow_data
              (stock_code,year,quarter,is_annual,report_type,data_source,value_type,
               operating_cf,investing_cf,financing_cf,capex,cash_end,depreciation)
            VALUES
              (:code,:year,2,FALSE,:report_type,'dart_q2_verified','cumulative',
               :operating_cf,:investing_cf,:financing_cf,:capex,:cash_end,:depreciation)
        """), params)
        return {"action": "inserted"}
    else:
        row_id, data_source = row
        marker = protected_data_source_marker(data_source)
        if marker is not None:
            return {"action": "skipped_protected", "row_id": row_id, "marker": marker, "protected_fields": ["*"]}
        params["row_id"] = row_id
        result = safe_collector_update(conn, "cash_flow_data", row_id, {
            "report_type": report_type, "value_type": "cumulative",
            **{k: params.get(k) for k in ("operating_cf", "investing_cf", "financing_cf", "cash_end", "depreciation")
               if params.get(k) is not None},
        })
        capex_result = _safe_q2_capex_update(conn, row_id, params.get("capex"))
        protected_fields = result.get("protected_fields", []) + capex_result.get("protected_fields", [])
        return {"action": "updated" if result.get("updated") or capex_result.get("updated") else "skipped_protected",
                "row_id": row_id, "capex": capex_result, "protected_fields": protected_fields}


def collect_one(dart, code: str, year: int, stats: dict | None = None) -> tuple[str, str]:
    last_error = "no CFS/OFS statement"
    for report_type in ("CFS", "OFS"):
        try:
            df = dart.finstate_all(code, year, REPORT_CODE, fs_div=report_type)
        except Exception as exc:
            last_error = str(exc)
            continue
        if df is None or df.empty:
            continue
        fin = _parse_fin_df(df, stock_code=code)
        if not any(fin.get(k) is not None for k in ("revenue", "operating_profit", "net_income", "total_assets")):
            last_error = "statement parsed without core values"
            continue
        cf = _parse_cf_df(df, stock_code=code)
        # 2026-10-04: 비12월 결산은 DART bsns_year(기간 종료 달력 연도) → 회계연도(결산 종료 연도). 반기 = 회계 2분기
        import fiscal_period as _fp
        fy, _ = _fp.to_fiscal(code, year, 2, False)
        with engine.begin() as conn:
            fin_result = _upsert_financial(conn, code, fy, report_type, fin)
            if stats is not None:
                stats.setdefault("financial_actions", {}).setdefault(fin_result["action"], 0)
                stats["financial_actions"][fin_result["action"]] += 1
                if fin_result.get("protected_fields"):
                    stats.setdefault("protected_skips", []).append({
                        "stock_code": code, "year": fy, "report_type": report_type,
                        "table": "financial_data", "row_id": fin_result["row_id"],
                        "fields": fin_result["protected_fields"],
                    })
            if any(cf.get(k) is not None for k in ("operating_cf", "investing_cf", "financing_cf", "capex")):
                result = _upsert_cashflow(conn, code, fy, report_type, cf)
                if stats is not None:
                    stats.setdefault("cashflow_actions", {}).setdefault(result["action"], 0)
                    stats["cashflow_actions"][result["action"]] += 1
                    if result.get("protected_fields"):
                        stats.setdefault("protected_skips", []).append({
                            "stock_code": code,
                            "year": fy,
                            "report_type": report_type,
                            "table": "cash_flow_data",
                            "row_id": result["row_id"],
                            "fields": result["protected_fields"],
                        })
        return "saved", report_type
    return "missing", last_error


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, default=datetime.now().year)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--sleep", type=float, default=0.12)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--retry-verified", action="store_true")
    parser.add_argument("--repair-bs-failures", action="store_true")
    parser.add_argument("--repair-core-nulls", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()

    codes = eligible_filed_codes(args.year)
    # 2026-10-05(§9-2-8 #5): 보고통화(USD·CNY 등) 종목은 원통화 그대로 저장돼 1/1,000 크기 값이 들어갔다 → 건너뛴다(환산은 convert_foreign_currency 경로)
    try:
        from db_compat import connect_primary_db as _cpd
        _c = _cpd(timeout=30, readonly=True)
        _fx = {r[0] for r in _c.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
        _c.close()
        codes = [code for code in codes if code not in _fx]
    except Exception:
        codes = [code for code in codes if not code.startswith("9")]  # 조회 실패 시 외국기업 코드(9xxxxx)라도 제외
    if args.repair_core_nulls:
        nulls = core_null_codes(args.year)
        codes = [code for code in codes if code in nulls]
    elif args.repair_bs_failures:
        failures = balance_identity_failure_codes(args.year)
        codes = [code for code in codes if code in failures]
    elif not args.retry_verified:
        done = verified_codes(args.year)
        codes = [code for code in codes if code not in done]
    if args.limit:
        codes = codes[:args.limit]

    stats = {
        "target": len(codes), "saved": 0, "missing": 0, "errors": 0,
        "details": [], "financial_actions": {}, "cashflow_actions": {},
        "protected_skips": [],
    }
    keys = get_dart_api_keys()
    worker_count = min(max(args.workers, 1), max(len(keys), 1), max(len(codes), 1))
    local = threading.local()
    key_lock = threading.Lock()
    key_index = iter(range(worker_count))

    def _worker(code: str) -> tuple[str, str, str]:
        if not hasattr(local, "dart"):
            with key_lock:
                idx = next(key_index)
            local.dart = RotatingOpenDartReader(keys=[keys[idx]])
        try:
            status, detail = collect_one(local.dart, code, args.year, stats)
            time.sleep(max(args.sleep, 0))
            return code, status, detail
        except Exception as exc:
            return code, "errors", str(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = [pool.submit(_worker, code) for code in codes]
        for idx, future in enumerate(concurrent.futures.as_completed(futures), 1):
            code, status, detail = future.result()
            stats[status] += 1
            if status != "saved":
                stats["details"].append({"stock_code": code, "status": status, "detail": detail})
            if idx % 50 == 0 or idx == len(codes):
                LOG.info("progress %s/%s saved=%s missing=%s errors=%s", idx, len(codes), stats["saved"], stats["missing"], stats["errors"])

    payload = json.dumps(stats, ensure_ascii=False, indent=2)
    try:
        from collection_health import record_collection_outcome
        record_collection_outcome(
            "DART재무재수집-Q2", attempted=len(codes),
            inserted=sum(v for k, v in stats["financial_actions"].items() if k == "inserted")
                     + sum(v for k, v in stats["cashflow_actions"].items() if k == "inserted"),
            status="success" if stats["errors"] == 0 else "failed",
            details={
                "updated": sum(v for k, v in stats["financial_actions"].items() if k == "updated")
                          + sum(v for k, v in stats["cashflow_actions"].items() if k == "updated"),
                "protected_skipped": len(stats["protected_skips"]),
                "financial_actions": stats["financial_actions"],
                "cashflow_actions": stats["cashflow_actions"],
            },
            exit_code=0 if stats["errors"] == 0 else 1,
        )
    except Exception as exc:
        LOG.warning("collection health recording failed: %s", exc)
    print(payload)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(payload + "\n", encoding="utf-8")
    return 0 if stats["errors"] == 0 else 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    raise SystemExit(main())
