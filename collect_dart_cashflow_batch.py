"""
collect_dart_cashflow_batch.py — 전종목 DART 현금흐름표 배치 수집

financial_data에 있는 종목(DART 공시 종목)에 대해
cash_flow_data 테이블을 채운다. 이미 있는 행은 건너뜀.

사용법:
  python3 collect_dart_cashflow_batch.py             # 전종목 (약 2500종목)
  python3 collect_dart_cashflow_batch.py --years 3   # 최근 3년만
  python3 collect_dart_cashflow_batch.py --missing   # cash_flow_data 전혀 없는 종목만
  python3 collect_dart_cashflow_batch.py --fill-missing  # 최근 N년 중 비어 있는 기간이 있는 종목
  python3 collect_dart_cashflow_batch.py --refill-depr   # depreciation=NULL 행만 재수집
  python3 collect_dart_cashflow_batch.py --limit 100 # 상위 N종목만
"""
from db_compat import connect_primary_db
import argparse
import contextlib
import logging
import os
import re
import sqlite3
import time
from datetime import date
from da_pipeline import dart_fallback_source, fnguide_source, record_dart_crosscheck
from write_protection import safe_collector_update
# Compatibility hook for existing tests/callers; this name still points to
# the collector-specific, field-level guard.
safe_update = safe_collector_update
from data_write_gate import gate_cashflow_row

import pandas as pd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)
_FX_CODES: set[str] = set()

def _safe_refill_capex(conn, code, year, quarter, is_annual, value):
    """Update only the matching ledger row through the shared protection gate."""
    rid = conn.execute(
        "SELECT id FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? ORDER BY id LIMIT 1",
        (code, year, quarter, is_annual),
    ).fetchone()
    if not rid:
        return 0
    return int(safe_update(conn, "cash_flow_data", rid[0], {"capex": value})["updated"])

def _safe_refill_cash_end(conn, code, year, quarter, is_annual, value):
    """cash_end 보충도 공통 보호(safe_update)를 거친다. 보호표식·data_fix_log 행은 덮어쓰지 않는다."""
    rid = conn.execute(
        "SELECT id FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? ORDER BY id LIMIT 1",
        (code, year, quarter, is_annual),
    ).fetchone()
    if not rid:
        return 0
    return int(safe_update(conn, "cash_flow_data", rid[0], {"cash_end": value})["updated"])


def _upsert_cashflow_row(conn, code, year, quarter, is_annual, values, source,
                         report_type="CFS", insert_only=False):
    """Write a cash-flow row through the production gate.

    ``insert_only`` is used by the quarterly catch-up path.  It keeps the
    long-standing refill/update behavior for the monthly collector while making
    the new path fail closed if a concurrent writer creates the key after its
    preflight check.
    """
    rid = conn.execute(
        "SELECT id FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND report_type=? ORDER BY id LIMIT 1",
        (code, year, quarter, is_annual, report_type),
    ).fetchone()
    if rid and insert_only:
        return 0
    ok, fixed, reason = gate_cashflow_row(conn, {
        "stock_code": code, "year": year, "quarter": quarter,
        "is_annual": is_annual, "report_type": report_type,
        "data_source": source, **values,
    })
    if not ok:
        logger.warning("cash-flow write skipped for %s %sQ%s: %s", code, year, quarter, reason)
        return 0
    values = fixed
    if rid:
        updates={k:v for k,v in values.items() if v is not None}
        updates['data_source']=source
        return int(safe_update(conn, "cash_flow_data", rid[0], updates)["updated"])
    conn.execute("""INSERT INTO cash_flow_data
        (stock_code,year,quarter,is_annual,report_type,operating_cf,investing_cf,financing_cf,capex,cash_end,depreciation,data_source)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", (code,year,quarter,is_annual,report_type,values.get('operating_cf'),values.get('investing_cf'),values.get('financing_cf'),values.get('capex'),values.get('cash_end'),values.get('depreciation'),source))
    return 1

def _load_fx_codes(conn):
    try:
        return {str(r[0]) for r in conn.execute("SELECT stock_code FROM stock_collection_config WHERE config_key='fs_quirk:reporting_currency'").fetchall()}
    except Exception as exc:
        logger.warning("FX code cache unavailable; skipping 9xxxxx/95xxxx candidates: %s", exc)
        return set()

DB_PATH  = "/Volumes/Realtek_NVME/stock_dashboard/runtime/stock.db"
RATE_SEC = 0.8   # DART API rate limit


def _get_dart():
    from dart_key_manager import RotatingOpenDartReader
    return RotatingOpenDartReader(quota_keys=["KEY1"])


def _latest_quarter() -> tuple[int, int]:
    """현재 공시된 최신 분기 (year, quarter)."""
    today = date.today()
    y, m = today.year, today.month
    if m < 5:   return y - 1, 4
    elif m < 8: return y, 1
    elif m < 11: return y, 2
    else:        return y, 3


_DEPR_KEYWORDS = [
    "감가상각비",
    "유형자산상각비",
    "유형자산의감가상각비",
    "유형자산감가상각비",
    "사용권자산감가상각비",
    "사용권자산의감가상각비",
    "사용권자산상각비",
    "투자부동산의감가상각비",
    "투자부동산감가상각비",
    "무형자산상각비",
    "무형자산의상각비",
]


# 2026-11-26 (Q3GAP): CF 합계·capex는 표준 계정ID 우선, 라벨 fallback도 정확 일치만.
# 부분문자열 매칭은 '기타채무(유형자산 취득)의 감소(증가)' 같은 조정행을 capex로
# 오인하고(000080), '순현금흐름' 계열 합계를 놓쳤다(금융업 다수).
CF_CORE_IDS = {
    "operating_cf": ("ifrs-full_CashFlowsFromUsedInOperatingActivities",),
    "investing_cf": ("ifrs-full_CashFlowsFromUsedInInvestingActivities",),
    "financing_cf": ("ifrs-full_CashFlowsFromUsedInFinancingActivities",),
}
CF_CAPEX_IDS = (
    "ifrs-full_PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    "ifrs-full_PurchaseOfPropertyPlantAndEquipment",
)
CF_CORE_LABELS = {
    "operating_cf": {"영업활동현금흐름", "영업활동으로인한현금흐름", "영업활동순현금흐름",
                     "영업활동으로인한순현금흐름", "영업활동으로인한순현금흐름액",
                     "영업활동으로부터의현금흐름"},
    "investing_cf": {"투자활동현금흐름", "투자활동으로인한현금흐름", "투자활동순현금흐름",
                     "투자활동으로인한순현금흐름", "투자활동으로인한순현금흐름액",
                     "투자활동으로부터의현금흐름"},
    "financing_cf": {"재무활동현금흐름", "재무활동으로인한현금흐름", "재무활동순현금흐름",
                     "재무활동으로인한순현금흐름", "재무활동으로인한순현금흐름액",
                     "재무활동으로부터의현금흐름"},
}
CF_CAPEX_LABELS = {"유형자산의취득", "유형자산취득", "유형자산의증가", "유형자산증가",
                   "유무형자산의취득", "유무형자산취득", "유무형자산의증가", "유무형자산증가"}
_CF_ROMAN_PREFIX = re.compile(r"^(?:[ⅠⅡⅢⅣⅤ]|[IVX]{1,4})\.")
_CF_ID_TO_FIELD = {aid: field for field, ids in CF_CORE_IDS.items() for aid in ids}
_CF_ID_TO_FIELD.update({aid: "capex" for aid in CF_CAPEX_IDS})


def _cf_label_key(value) -> str:
    text = re.sub(r"\s+|[()（）]", "", str(value or ""))
    return _CF_ROMAN_PREFIX.sub("", text)


def extract_cf_values(rows) -> dict:
    """CF 합계·capex를 표준ID → 정확 라벨 순으로 추출한다(부분문자열 금지)."""
    out: dict[str, float] = {}
    for row in rows:
        if str(row.get("sj_div") or "").strip().upper() != "CF":
            continue
        field = _CF_ID_TO_FIELD.get(row.get("account_id"))
        if field is None or field in out:
            continue
        value = _parse_val(row, "thstrm_amount")
        if value is None:
            continue
        out[field] = abs(value) if field == "capex" else value
    for row in rows:
        if str(row.get("sj_div") or "").strip().upper() != "CF":
            continue
        key = _cf_label_key(row.get("account_nm"))
        for field, labels in CF_CORE_LABELS.items():
            if field in out or key not in labels:
                continue
            value = _parse_val(row, "thstrm_amount")
            if value is not None:
                out[field] = value
        if "capex" not in out and key in CF_CAPEX_LABELS:
            value = _parse_val(row, "thstrm_amount")
            if value is not None:
                out["capex"] = abs(value)
    return out


def _is_sparse_cashflow_row(row: sqlite3.Row | tuple | None) -> bool:
    if row is None:
        return True
    values = row[0:6]
    return all(v is None for v in values)


def _has_null_depreciation(row: sqlite3.Row | tuple | None) -> bool:
    if row is None:
        return True
    # row index 5 = depreciation
    return row[5] is None


def _parse_val(row, col: str) -> float | None:
    """DataFrame row에서 숫자 추출. 실패 시 None."""
    v = row.get(col)
    if v is None or (hasattr(v, '__class__') and pd.isna(v)):
        return None
    try:
        return float(str(v).replace(",", ""))
    except Exception:
        return None


def collect_one(
    dart,
    conn: sqlite3.Connection,
    code: str,
    years: int,
    refill_sparse: bool = False,
    refill_depr: bool = False,
    refill_cash: bool = False,
    refill_capex: bool = False,
    target_periods: set[tuple[int, int]] | None = None,
    capture: bool = False,
    raw_rows: dict[tuple[int, int, str], pd.DataFrame] | None = None,
) -> int | list[dict]:
    """단일 종목 현금흐름표 수집.

    With ``capture=True`` the same parser returns a list of candidate payloads
    and performs no ledger write.  ``raw_rows`` lets the quarterly catch-up
    parse the raw responses it already fetched instead of making a second API
    call.  The default path remains backward-compatible and returns the number
    of rows saved.
    """
    latest_y, latest_q = _latest_quarter()
    qmap = {"11011": 4, "11013": 1, "11012": 2, "11014": 3}
    saved = 0
    captured = []

    for year in range(latest_y, latest_y - years, -1):
        for rcode, qnum in qmap.items():
            if year > latest_y or (year == latest_y and qnum > latest_q):
                continue
            # bool, not 1/0: cash_flow_data.is_annual is boolean in PostgreSQL (int params fail there).
            is_annual = rcode == "11011"
            if target_periods is not None and (year, qnum) not in target_periods:
                continue

            # 스킵 조건
            exists = conn.execute(
                """
                SELECT operating_cf, investing_cf, financing_cf, capex, cash_end, depreciation, data_source
                FROM cash_flow_data
                WHERE stock_code=? AND year=? AND quarter=? AND is_annual=?
                  AND COALESCE(report_type, 'CFS')='CFS'
                """,
                (code, year, qnum, is_annual)
            ).fetchone()

            skip = False
            if exists and not capture:
                if refill_depr and _has_null_depreciation(exists):
                    skip = False   # depreciation 재시도
                elif refill_sparse and _is_sparse_cashflow_row(exists):
                    skip = False
                elif refill_cash and exists[4] is None:
                    skip = False   # cash_end 재시도 (2026-07-21: 이 게이트가 refill_cash/
                                   # refill_capex를 아예 체크 안 해 항상 skip=True로 빠지던
                                   # 버그 수정 — exists가 있으면 API호출 전에 무조건 건너뛰고
                                   # 있었음)
                elif refill_capex and exists[3] is None:
                    skip = False   # capex 재시도 (2026-07-21 신규)
                else:
                    skip = True
            if skip:
                continue

            fn_data = None
            selected_fs = None
            for fs in ["CFS", "OFS"]:
                if raw_rows is not None:
                    df = raw_rows.get((year, qnum, fs))
                else:
                    try:
                        with open(os.devnull, "w") as devnull, contextlib.redirect_stdout(devnull):
                            df = dart.finstate_all(code, year, rcode, fs_div=fs)
                    except Exception:
                        df = None
                    time.sleep(0.2)
                if df is not None and not df.empty:
                    fn_data = df
                    selected_fs = fs
                    break

            if fn_data is None or fn_data.empty:
                continue

            m = {k: None for k in ["operating_cf", "investing_cf", "financing_cf",
                                    "capex", "cash_end", "depreciation"]}
            depr_sum = 0.0
            depr_found = False

            for _, row in fn_data.iterrows():
                acc = str(row.get("account_nm", "")).replace(" ", "")
                sj  = str(row.get("sj_div", "")).strip()  # CF / BS / IS 등
                if not acc:
                    continue

                # ── CF 항목 ────────────────────────────────────────────────
                val = _parse_val(row, "thstrm_amount")
                if val is not None:
                    if any(k in acc for k in [
                        "현금및현금성자산의기말잔액", "기말의현금및현금성자산",
                        "현금및현금성자산기말잔액", "기말현금및현금성자산",
                        "현금및현금성자산의기말", "기말의현금",
                    ]):
                        m["cash_end"] = val
                    # 감가상각: 여러 항목 합산 (주요 항목만 — 중간계 항목 제외)
                    elif any(kw == acc for kw in _DEPR_KEYWORDS):
                        depr_sum += abs(val)
                        depr_found = True
                    # 부분문자열 매칭 (키워드 포함하지만 정확히 일치하지 않는 경우)
                    elif any(kw in acc for kw in _DEPR_KEYWORDS) and sj == "CF":
                        # "감가상각비및상각비" 같은 집계 계정 → 아직 depr_found 안됐을 때만
                        if not depr_found:
                            depr_sum = max(depr_sum, abs(val))
                            depr_found = True

            # CF 합계·capex는 표준ID/정확라벨 추출기 결과로만 채운다.
            cf_exact = extract_cf_values(fn_data.to_dict("records"))
            for _field in CF_CORE_IDS:
                if cf_exact.get(_field) is not None:
                    m[_field] = cf_exact[_field]
            if cf_exact.get("capex") is not None:
                m["capex"] = cf_exact["capex"]

            if depr_found:
                m["depreciation"] = depr_sum if depr_sum > 0 else None

            # refill_depr 모드: depreciation만 업데이트
            if refill_depr and exists and not _is_sparse_cashflow_row(exists):
                if m["depreciation"] is not None:
                    for _attempt in range(5):
                        try:
                            source = exists[6] if len(exists) > 6 else None
                            if fnguide_source(source):
                                break
                            rid = conn.execute("SELECT id FROM cash_flow_data WHERE stock_code=? AND year=? AND quarter=? AND is_annual=? AND depreciation IS NULL", (code, year, qnum, is_annual)).fetchone()
                            if rid:
                                saved += int(safe_update(conn, "cash_flow_data", rid[0], {"depreciation": m["depreciation"], "data_source": "dart_fallback"})["updated"])
                            break
                        except Exception as e:
                            if "locked" in str(e).lower() and _attempt < 4:
                                time.sleep(2 ** _attempt)
                                continue
                            logger.warning(f"[{code}] {year}Q{qnum} depr 업데이트 실패: {e}")
                            break
                continue

            # refill_capex 모드: capex만 업데이트 (2026-07-21 신규, "증가" 계열 라벨 추가 후 재수집용)
            if refill_capex and exists and not _is_sparse_cashflow_row(exists):
                if m["capex"] is not None:
                    for _attempt in range(5):
                        try:
                            saved += _safe_refill_capex(conn, code, year, qnum, is_annual, m["capex"])
                            break
                        except Exception as e:
                            if "locked" in str(e).lower() and _attempt < 4:
                                time.sleep(2 ** _attempt)
                                continue
                            logger.warning(f"[{code}] {year}Q{qnum} capex 업데이트 실패: {e}")
                            break
                continue

            # refill_cash 모드: cash_end만 업데이트
            if refill_cash and exists and not _is_sparse_cashflow_row(exists):
                if m["cash_end"] is not None:
                    for _attempt in range(5):
                        try:
                            saved += _safe_refill_cash_end(conn, code, year, qnum, is_annual, m["cash_end"])
                            break
                        except Exception as e:
                            if "locked" in str(e).lower() and _attempt < 4:
                                time.sleep(2 ** _attempt)
                                continue
                            logger.warning(f"[{code}] {year}Q{qnum} cash_end 업데이트 실패: {e}")
                            break
                continue

            if all(v is None for v in m.values()):
                continue

            if capture:
                captured.append({
                    "stock_code": code, "year": year, "quarter": qnum,
                    "is_annual": bool(is_annual), "report_type": selected_fs or "CFS",
                    "values": dict(m), "raw_rows": fn_data.to_dict(orient="records"),
                })
                continue

            for _attempt in range(5):
                try:
                    saved += _upsert_cashflow_row(conn, code, year, qnum, is_annual, m, 'dart_fallback' if m["depreciation"] is not None else 'dart', report_type=selected_fs or "CFS")
                    break
                except Exception as e:
                    if "locked" in str(e).lower() and _attempt < 4:
                        time.sleep(2 ** _attempt)
                        continue
                    logger.warning(f"[{code}] {year}Q{qnum} 저장 실패: {e}")
                    break

    if capture:
        return captured
    if saved:
        conn.commit()
    return saved


def _expected_periods(years: int) -> list[tuple[int, int, int]]:
    latest_y, latest_q = _latest_quarter()
    qnums = [4, 1, 2, 3]
    periods: list[tuple[int, int, int]] = []
    for year in range(latest_y, latest_y - years, -1):
        for qnum in qnums:
            if year > latest_y or (year == latest_y and qnum > latest_q):
                continue
            periods.append((year, qnum, 1 if qnum == 4 else 0))
    return periods


def _codes_with_missing_periods(conn: sqlite3.Connection, codes: list[str], years: int) -> list[str]:
    periods = _expected_periods(years)
    sparse_codes: list[str] = []
    for code in codes:
        existing = set(
            conn.execute(
                """
                SELECT year, quarter, is_annual
                FROM cash_flow_data
                WHERE stock_code=?
                """,
                (code,),
            ).fetchall()
        )
        if any(period not in existing for period in periods):
            sparse_codes.append(code)
    return sparse_codes


_PREFERRED_NAME_PAT = re.compile(r"\d?우[A-Z]?$")


def _eligible_stock_codes(conn: sqlite3.Connection) -> list[str]:
    """2026-07-20 수정: stock_meta 경유 종목은 stock_universe.stock_type 필터를 안 거쳐 우선주가
    섞여 들어옴(실측: 대상 350종목 중 48%가 우선주 — 하이트진로2우B/유한양행우 등). 우선주는
    DART corp_code가 보통주와 같아 financial_data(매출/영업이익)는 정상 채워지지만, 이 수집기의
    현금흐름 조회는 항상 0건 반환 — 대상에서 제외해야 실제 채워질 종목만 재수집 대상이 됨.
    stock_type이 NULL인 경우가 많아 신뢰 불가 → 종목명 접미사 패턴(우선주 명명 규칙)으로 판별."""
    rows = conn.execute("""
        WITH market_codes AS (
            SELECT stock_code
            FROM stock_meta
            WHERE UPPER(COALESCE(market, '')) IN ('KOSPI', 'KOSDAQ')
            UNION
            SELECT stock_code
            FROM stock_universe
            WHERE market IN ('유가증권', '코스피', '코스닥', 'KOSPI', 'KOSDAQ')
              AND COALESCE(stock_type, '보통주') = '보통주'
        )
        SELECT DISTINCT f.stock_code, su.stock_name
        FROM financial_data f
        JOIN market_codes m ON m.stock_code = f.stock_code
        LEFT JOIN stock_universe su ON su.stock_code = f.stock_code
        WHERE f.stock_code GLOB '[0-9][0-9][0-9][0-9][0-9][0-9]'
        ORDER BY f.stock_code
    """).fetchall()
    return [code for code, name in rows if not (name and _PREFERRED_NAME_PAT.search(name))]


def _codes_with_null_depreciation(conn: sqlite3.Connection, codes: list[str], years: int) -> list[str]:
    """depreciation=NULL인 행이 존재하는 종목 목록."""
    periods = _expected_periods(years)
    result = []
    for code in codes:
        rows = conn.execute(
            """
            SELECT year, quarter, is_annual, depreciation
            FROM cash_flow_data
            WHERE stock_code=?
            """,
            (code,)
        ).fetchall()
        existing_map = {(r[0], r[1], r[2]): r[3] for r in rows}
        for (y, q, ia) in periods:
            if (y, q, ia) in existing_map and existing_map[(y, q, ia)] is None:
                result.append(code)
                break
    return result


def _codes_with_null_cash_end(conn: sqlite3.Connection, codes: list[str], years: int) -> list[str]:
    """cash_end=NULL인 행이 존재하는 종목 목록."""
    periods = [(y, 4, 1) for y in range(2022, 2026)]  # 연간 연도별만
    result = []
    for code in codes:
        rows = conn.execute(
            "SELECT year, quarter, is_annual, cash_end FROM cash_flow_data WHERE stock_code=? AND is_annual=TRUE",
            (code,)
        ).fetchall()
        existing_map = {(r[0], r[1], r[2]): r[3] for r in rows}
        for (y, q, ia) in periods:
            if (y, q, ia) in existing_map and existing_map[(y, q, ia)] is None:
                result.append(code)
                break
    return result


def _codes_with_null_capex(conn: sqlite3.Connection, codes: list[str], years: int) -> list[str]:
    """capex=NULL인 분기 행이 존재하는 종목 목록 (2026-07-21 신규, '증가' 라벨 추가 후 재수집용)."""
    periods = _expected_periods(years)
    result = []
    for code in codes:
        rows = conn.execute(
            "SELECT year, quarter, is_annual, capex FROM cash_flow_data WHERE stock_code=?",
            (code,)
        ).fetchall()
        existing_map = {(r[0], r[1], r[2]): r[3] for r in rows}
        for (y, q, ia) in periods:
            if (y, q, ia) in existing_map and existing_map[(y, q, ia)] is None:
                result.append(code)
                break
    return result


def run(
    years: int = 5,
    missing_only: bool = False,
    fill_missing: bool = False,
    refill_depr: bool = False,
    refill_cash: bool = False,
    refill_capex: bool = False,
    limit: int | None = None,
):
    conn = connect_primary_db(timeout=60)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    global _FX_CODES
    _FX_CODES = _load_fx_codes(conn)

    # 대상 종목: financial_data가 있고 시장구분이 코스피/코스닥인 6자리 국내 보통주
    codes = _eligible_stock_codes(conn)
    before_fx = len(codes)
    codes = [c for c in codes if c not in _FX_CODES and not (not _FX_CODES and (str(c).startswith("9") or str(c).startswith("95")))]
    logger.warning("Skipped %d FX/raw-currency candidates", before_fx - len(codes))

    if missing_only:
        have = set(r[0] for r in conn.execute(
            "SELECT DISTINCT stock_code FROM cash_flow_data"
        ).fetchall())
        codes = [c for c in codes if c not in have]
    elif fill_missing:
        codes = _codes_with_missing_periods(conn, codes, years)
    elif refill_depr:
        codes = _codes_with_null_depreciation(conn, codes, years)
    elif refill_cash:
        codes = _codes_with_null_cash_end(conn, codes, years)
    elif refill_capex:
        codes = _codes_with_null_capex(conn, codes, years)

    if limit:
        codes = codes[:limit]

    total = len(codes)
    logger.info(
        f"대상: {total}종목 | 최근 {years}년 | "
        f"missing_only={missing_only} fill_missing={fill_missing} refill_depr={refill_depr}"
    )

    dart   = _get_dart()
    ok     = 0
    errors = 0

    for i, code in enumerate(codes, 1):
        try:
            n = collect_one(
                dart, conn, code, years,
                refill_sparse=fill_missing,
                refill_depr=refill_depr,
                refill_cash=refill_cash,
                refill_capex=refill_capex,
            )
            ok += n
            if n:
                logger.info(f"[{i}/{total}] {code}: {n}건 저장/수정")
        except Exception as e:
            errors += 1
            logger.warning(f"[{i}/{total}] {code} 오류: {e}")

        if i % 50 == 0:
            logger.info(f"진행: {i}/{total} | 저장 {ok}건 | 오류 {errors}건")

        time.sleep(RATE_SEC)

    conn.close()
    logger.info(f"완료: {total}종목 처리 | {ok}건 저장 | {errors}건 오류")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="실제 현금흐름 쓰기 (승인 참조 필수)")
    ap.add_argument("--approval-ref", default="",
                    help="외부 승인 참조 (필수: --apply와 함께)")
    ap.add_argument("--years",        type=int,  default=5,    help="수집 연수 (기본 5년)")
    ap.add_argument("--missing",      action="store_true",      help="cash_flow_data 없는 종목만")
    ap.add_argument("--fill-missing", action="store_true",      help="최근 N년 중 누락 기간이 있는 종목 보강")
    ap.add_argument("--refill-depr",  action="store_true",      help="depreciation=NULL인 행만 재수집/추정")
    ap.add_argument("--refill-cash",  action="store_true",      help="cash_end=NULL인 연간 행만 재수집")
    ap.add_argument("--refill-capex", action="store_true",      help="capex=NULL인 분기 행만 재수집 (2026-07-21 신규, '증가' 라벨 추가 후)")
    ap.add_argument("--limit",        type=int,  default=None,  help="최대 종목수")
    args = ap.parse_args()
    if not args.apply:
        print("READ-ONLY: cash-flow batch requires --apply --approval-ref; no DB/network access")
        raise SystemExit(0)
    ref = str(args.approval_ref or "").strip()
    if not ref:
        print("REFUSED: --apply requires --approval-ref")
        raise SystemExit(2)
    run(
        years=args.years,
        missing_only=args.missing,
        fill_missing=args.fill_missing,
        refill_depr=args.refill_depr,
        refill_cash=args.refill_cash,
        refill_capex=args.refill_capex,
        limit=args.limit,
    )
