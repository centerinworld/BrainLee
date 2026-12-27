#!/usr/bin/env python3
"""P0-6: financial_facts_pit에 rcept_dt(실제 접수일) 컬럼 추가 및 available_at 정확화.

현황: financial_facts_pit.available_at은 '법정기한 추정'(기간 말 + 45/90일)으로 채워짐.
목표: dart_disclosures에서 실제 rcept_dt를 찾아 PIT 정확도를 높임.
  - available_at 갱신: 실제 접수일로 교체
  - available_basis 갱신: "법정기한 추정" → "실제접수일"
  - rcept_dt 컬럼 신규: 실제 접수일 저장 (없으면 NULL)

보고서 유형 매핑:
  quarter=0 → '사업보고서'  (해당연도+1 의 초반 접수)
  quarter=1 → '1분기보고서' (해당연도 5월 전후)
  quarter=2 → '반기보고서'  (해당연도 8월 전후)
  quarter=3 → '3분기보고서' (해당연도 11월 전후)

매칭 전략:
  Q>0: rcept_dt BETWEEN '<year>0101' AND '<year>1231', report_nm LIKE '%<type>%'
  Q=0: rcept_dt BETWEEN '<year>1101' AND '<year+1>0630', report_nm LIKE '%사업보고서%'
       (사업보고서는 회계연도 말 + 90일 이내이므로 12~3월 제출)

실행:
  dry-run : PYTHONPATH=runtime_pg_bootstrap:. venv/bin/python3 scripts/review/enhance_pit_rcept_dt_20261017.py
  apply   : ... --apply
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PIT_TABLE = "financial_facts_pit_legacy_20261030"  # never mutate versioned append-only PIT
sys.path.insert(0, str(ROOT))
from db_compat import connect_primary_db  # noqa: E402

# dart_disclosures.rcept_dt 형식: 'YYYY-MM-DD' (10자)
# DART API 보고서명 실제 예시:
#   '사업보고서 (2025.12)', '분기보고서 (2026.03)', '반기보고서 (2026.06)'
# → Q1/Q3 모두 '분기보고서', 접수일 범위로 Q1 vs Q3 구분
_REPORT_TYPE_FILTER = {
    0: ("사업보고서", None),
    1: ("분기보고서", None),   # Q1: 3~7월 접수 범위로 구분
    2: ("반기보고서", None),
    3: ("분기보고서", None),   # Q3: 9월~다음해 1월 접수 범위로 구분
}

# 접수일 범위: dart_disclosures.rcept_dt는 'YYYY-MM-DD' 형식
_RCEPT_MONTH_RANGE = {
    0: ("-11-01", "-06-30"),   # year+'-11-01' ~ (year+1)+'-06-30'  (사업보고서 12~3월)
    1: ("-03-01", "-07-31"),   # Q1 분기보고서 3~7월
    2: ("-06-01", "-10-31"),   # 반기보고서 6~10월
    3: ("-09-01", "-01-31"),   # Q3 분기보고서 9월~다음해 1월
}


def _rcept_window(year: int, quarter: int) -> tuple[str, str]:
    """dart_disclosures rcept_dt 비교용 YYYY-MM-DD 범위 반환."""
    mo_start, mo_end = _RCEPT_MONTH_RANGE[quarter]
    if quarter in (0, 3):
        return f"{year}{mo_start}", f"{year + 1}{mo_end}"
    return f"{year}{mo_start}", f"{year}{mo_end}"


def _normalize_dt(dt_raw: str) -> str | None:
    """DART 접수일을 검증된 ``YYYY-MM-DD``로 정규화한다."""
    s = str(dt_raw).strip()
    if len(s) == 8 and s.isdigit():
        s = f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if len(s) != 10 or s[4] != "-" or s[7] != "-":
        return None
    try:
        datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        return None
    return s


def _lookup_rcept_dt(conn, sqlite: bool, code: str, year: int, quarter: int) -> str | None:
    """dart_disclosures에서 해당 종목·보고서 유형의 실제 접수일을 찾는다.

    YYYYMMDD(8자)와 YYYY-MM-DD(10자) 혼재 대응:
      REPLACE(rcept_dt, '-', '') 로 정규화 후 YYYYMMDD 범위와 비교.
    반환값: 항상 'YYYY-MM-DD' 형식 문자열 또는 None
    """
    type_like, type_excl = _REPORT_TYPE_FILTER.get(quarter, ("사업보고서", None))
    dt_start, dt_end = _rcept_window(year, quarter)
    # 범위도 YYYYMMDD로 정규화 (REPLACE 비교에 맞춤)
    dt_start_8 = dt_start.replace("-", "")
    dt_end_8 = dt_end.replace("-", "")
    ph = "?" if sqlite else "%s"

    # REPLACE(rcept_dt, '-', '') → YYYYMMDD 정규화 후 범위 비교
    sql = (f"SELECT rcept_dt FROM dart_disclosures "
           f"WHERE stock_code={ph} AND report_nm LIKE {ph} "
           f"AND REPLACE(rcept_dt, '-', '') >= {ph} "
           f"AND REPLACE(rcept_dt, '-', '') <= {ph} ")
    params: list = [code, f"%{type_like}%", dt_start_8, dt_end_8]

    if type_excl:
        sql += f"AND report_nm NOT LIKE {ph} "
        params.append(f"%{type_excl}%")

    # 잘못된 날짜가 정렬상 앞서도 유효한 후보를 놓치지 않도록
    # 후보 전체를 읽어 Python에서 형식과 실제 날짜를 재검증한다.
    sql += "ORDER BY REPLACE(rcept_dt, '-', '') ASC"

    try:
        rows = conn.execute(sql, params).fetchall()
        valid = [_normalize_dt(row[0]) for row in rows]
        valid = [dt for dt in valid if dt is not None]
        return valid[0] if valid else None
    except Exception:
        return None


def _has_column(conn, sqlite: bool, table: str, col: str) -> bool:
    if sqlite:
        info = conn.execute(f"PRAGMA table_info({table})").fetchall()
        return any(r[1] == col for r in info)
    else:
        row = conn.execute(
            "SELECT COUNT(*) FROM information_schema.columns "
            "WHERE table_name=%s AND column_name=%s", (table, col)).fetchone()
        return bool(row and row[0])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--sample", type=int, default=0,
                    help="dry-run 시 매칭 샘플 출력 수 (기본 0)")
    a = ap.parse_args()

    conn = connect_primary_db(timeout=900, readonly=not a.apply)
    try:
        conn.execute("SELECT pg_backend_pid()")
        sqlite = False
    except Exception:
        sqlite = True

    # ── dart_disclosures 존재 확인 ───────────────────────────────────────────
    try:
        conn.execute("SELECT 1 FROM dart_disclosures LIMIT 1")
    except Exception:
        sys.exit("[FATAL] dart_disclosures 테이블이 없음. collect_dart_disclosures.py 먼저 실행 필요.")

    # ── financial_facts_pit 전체 로드 ────────────────────────────────────────
    pit_rows = conn.execute(
        "SELECT stock_code, year, quarter, report_type, field, value_kind, available_at, available_basis "
        f"FROM {PIT_TABLE} WHERE value_kind='as_reported'"
    ).fetchall()

    if not pit_rows:
        sys.exit("[FATAL] financial_facts_pit에 as_reported 행이 없음. build_financial_pit_20261003.py 먼저 실행 필요.")

    # ── 종목·연도·분기 조합별 rcept_dt 일괄 조회 (중복 제거로 API 최소화) ────
    # key: (stock_code, year, quarter) → rcept_dt or None
    combos: set[tuple] = {(r[0], r[1], r[2]) for r in pit_rows}
    rcept_map: dict[tuple, str | None] = {}
    matched = 0
    for (code, year, quarter) in combos:
        dt = _lookup_rcept_dt(conn, sqlite, code, year, quarter)
        rcept_map[(code, year, quarter)] = dt
        if dt:
            matched += 1

    total_combos = len(combos)
    match_rate = round(100 * matched / total_combos, 2) if total_combos else 0.0

    # ── 업데이트 대상 행 선별 ────────────────────────────────────────────────
    # as_reported 행 중 rcept_dt를 찾은 것만 available_at 갱신 대상
    updates: list[tuple] = []  # (new_available_at, rcept_dt, stock_code, year, quarter, report_type, field, value_kind)
    for r in pit_rows:
        code, year, quarter, rep_type, field, value_kind, cur_avail, cur_basis = r
        dt = rcept_map.get((code, year, quarter))
        if dt and len(dt) == 10:
            new_avail = dt  # already YYYY-MM-DD format
            # PostgreSQL DATE는 datetime.date로, SQLite는 문자열로 반환될 수 있다.
            current_avail = str(cur_avail)[:10] if cur_avail is not None else None
            if new_avail != current_avail or cur_basis != "실제접수일":
                updates.append((new_avail, dt, code, year, quarter, rep_type, field, value_kind))

    # 샘플 출력
    sample_list = []
    if a.sample > 0:
        for u in updates[:a.sample]:
            sample_list.append({
                "code": u[2], "year": u[3], "quarter": u[4],
                "field": u[6], "new_available_at": u[0], "rcept_dt": u[1]
            })

    res = {
        "at": datetime.now().isoformat(timespec="seconds"),
        "mode": "apply" if a.apply else "dry_run",
        "total_combos": total_combos,
        "matched_combos": matched,
        "match_rate_pct": match_rate,
        "pit_as_reported_rows": len(pit_rows),
        "update_planned": len(updates),
        "sample": sample_list,
    }

    if not a.apply:
        print(json.dumps(res, ensure_ascii=False))
        print(f"[dry-run] {len(updates):,}행 갱신 예정 (매칭률 {match_rate}%)")
        return

    if not updates:
        print(json.dumps(res, ensure_ascii=False))
        print("[apply] 갱신 대상 없음 — 이미 최신")
        return

    # ── apply: rcept_dt 컬럼 추가 (없으면) + available_at·available_basis 갱신 ─
    run_id = f"pit_rcept_{uuid.uuid4().hex[:10]}"
    now = datetime.now().isoformat(timespec="seconds")
    ph = "?" if sqlite else "%s"

    if not _has_column(conn, sqlite, "financial_facts_pit", "rcept_dt"):
        conn.execute(f"ALTER TABLE {PIT_TABLE} ADD COLUMN rcept_dt TEXT")
        print("[apply] rcept_dt 컬럼 추가 완료")

    conn.executemany(
        f"UPDATE {PIT_TABLE} SET available_at={ph}, available_basis='실제접수일', rcept_dt={ph} "
        f"WHERE stock_code={ph} AND year={ph} AND quarter={ph} "
        f"AND report_type={ph} AND field={ph} AND value_kind={ph}",
        updates
    )

    try:
        conn.execute("SELECT setval('data_fix_log_id_seq',(SELECT MAX(id) FROM data_fix_log))")
    except Exception:
        pass
    conn.execute(
        f"INSERT INTO data_fix_log(fixed_at,table_name,scope,row_count,fix_rule,"
        f"old_value_summary,new_value_summary,source,run_id) "
        f"VALUES ({ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph},{ph})",
        (now, "financial_facts_pit", "rcept_dt available_at 정확화", len(updates),
         "dart_disclosures에서 실제 접수일 조회 → available_at·available_basis·rcept_dt 갱신",
         f"매칭률 {match_rate}%, {matched}/{total_combos} combos",
         json.dumps({"updated_rows": len(updates), "run_id": run_id}, ensure_ascii=False),
         "scripts/review/enhance_pit_rcept_dt_20261017.py", run_id))

    conn.commit()

    # ── readback: 임시 기대값 표와 일괄 비교 ────────────────────────────────
    # 92만 행을 개별 SELECT하면 apply가 시간 제한에 걸릴 수 있으므로,
    # 임시 테이블에 기대값을 적재한 뒤 한 번의 JOIN으로 전체를 검증한다.
    conn.execute("DROP TABLE IF EXISTS _pit_rcept_expected")
    conn.execute("""CREATE TEMP TABLE _pit_rcept_expected (
        stock_code TEXT, year INT, quarter INT, report_type TEXT, field TEXT,
        value_kind TEXT, expected_available_at DATE, expected_rcept_dt TEXT,
        expected_basis TEXT)""")
    expected_rows = [
        (code, year, quarter, rep_type, field, value_kind,
         new_avail, rcept_dt, "실제접수일")
        for new_avail, rcept_dt, code, year, quarter, rep_type, field, value_kind in updates
    ]
    conn.executemany(
        f"INSERT INTO _pit_rcept_expected VALUES ({','.join([ph] * 9)})",
        expected_rows)
    distinct_op = "IS NOT" if sqlite else "IS DISTINCT FROM"
    mismatch = conn.execute(
        f"""SELECT COUNT(*) FROM _pit_rcept_expected e
        LEFT JOIN {PIT_TABLE} p
          ON p.stock_code=e.stock_code AND p.year=e.year AND p.quarter=e.quarter
         AND p.report_type=e.report_type AND p.field=e.field AND p.value_kind=e.value_kind
        WHERE p.stock_code IS NULL
           OR p.available_at {distinct_op} e.expected_available_at
           OR p.rcept_dt {distinct_op} e.expected_rcept_dt
           OR p.available_basis {distinct_op} e.expected_basis"""
    ).fetchone()[0]
    if mismatch:
        sys.exit(f"[FATAL] P0-6 readback 불일치 {mismatch}건")
    readback = len(updates)
    sample_check = conn.execute(
        f"SELECT stock_code, year, quarter, available_at, rcept_dt, available_basis "
        f"FROM {PIT_TABLE} WHERE available_basis='실제접수일' LIMIT 5"
    ).fetchall()

    res.update({
        "applied": True, "run_id": run_id,
        "readback_실제접수일_rows": readback,
        "readback_checked": len(updates),
        "readback_mismatch": mismatch,
        "readback_sample": [[str(v) if v is not None else None for v in r] for r in sample_check],
    })
    print(json.dumps(res, ensure_ascii=False))
    print(f"[apply 완료] {len(updates):,}행 갱신, readback 실제접수일={readback:,}행")


if __name__ == "__main__":
    main()
